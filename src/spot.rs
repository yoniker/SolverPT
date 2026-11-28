use std::collections::{BTreeMap, BTreeSet};
use std::path::Path;

use engine::cards::{self, Card};
use engine::cfr::{DcfrParams, StorageMode};
use engine::config::{
    BetSizings, NodeLock, PlayerSizings, Rake, Sizings, SolveConfig, StreetSizings,
};
use engine::nlhe::NlheGame;
use engine::tree::{Action, GameTree, NodeKind};
use serde::{Deserialize, Serialize};

pub const MIB: usize = 1024 * 1024;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Spot {
    board: String,
    oop_range: String,
    ip_range: String,
    starting_pot: f64,
    effective_stack: f64,
    #[serde(default = "one")]
    big_blind: f64,
    #[serde(default = "cent")]
    chip_unit: f64,
    #[serde(default)]
    rake: Rake,
    #[serde(default)]
    pub betting: Betting,
    #[serde(default)]
    pub solve: Settings,
    pub auto: Option<AutoSizing>,
    #[serde(default)]
    pub locks: Vec<Lock>,
}

fn one() -> f64 {
    1.0
}

fn cent() -> f64 {
    0.01
}

#[derive(Deserialize)]
#[serde(default, deny_unknown_fields)]
pub struct Betting {
    pub bets: Vec<f64>,
    pub raises: Vec<f64>,
    all_in: bool,
    raise_cap: Option<u32>,
    sizings: Option<BetSizings>,
}

impl Default for Betting {
    fn default() -> Self {
        Self {
            bets: vec![50.0],
            raises: Vec::new(),
            all_in: true,
            raise_cap: None,
            sizings: None,
        }
    }
}

impl Betting {
    fn common_sizings(&self, bets: &[f64], raises: &[f64]) -> BetSizings {
        let street = StreetSizings {
            bet: Sizings::new(bets, self.all_in),
            raise: Sizings::new(raises, self.all_in),
            donk: Sizings::new(bets, self.all_in),
        };
        let player = PlayerSizings {
            flop: street.clone(),
            turn: street.clone(),
            river: street,
        };
        BetSizings {
            oop: player.clone(),
            ip: player,
        }
    }

    fn manual_sizings(&self) -> BetSizings {
        self.sizings
            .clone()
            .unwrap_or_else(|| self.common_sizings(&self.bets, &self.raises))
    }
}

#[derive(Clone, Copy, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Memory {
    F32,
    I16,
}

impl Memory {
    pub fn mode(self) -> StorageMode {
        match self {
            Self::F32 => StorageMode::F32,
            Self::I16 => StorageMode::I16,
        }
    }

    pub fn bytes_per_entry(self) -> usize {
        match self {
            Self::F32 => 8,
            Self::I16 => 4,
        }
    }
}

#[derive(Deserialize)]
#[serde(default, deny_unknown_fields)]
pub struct Settings {
    pub algorithm: Algorithm,
    pub target_pct_pot: f64,
    pub max_iterations: u64,
    pub audit_every: u64,
    pub memory: Memory,
    pub memory_budget_mib: usize,
    pub threads: Option<usize>,
    pub time_limit_ms: Option<u64>,
}

impl Default for Settings {
    fn default() -> Self {
        Self {
            algorithm: Algorithm::Dcfr,
            target_pct_pot: 0.1,
            max_iterations: 500,
            audit_every: 16,
            memory: Memory::F32,
            memory_budget_mib: 2048,
            threads: None,
            time_limit_ms: None,
        }
    }
}

#[derive(Clone, Copy, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Algorithm {
    Dcfr,
    CfrPlus,
    HsDcfr15,
    HsDcfr30,
}

impl Algorithm {
    pub fn params(self, config: &SolveConfig, iteration: u64, horizon: u64) -> DcfrParams {
        match self {
            Self::Dcfr => DcfrParams::from_config(config),
            Self::CfrPlus => DcfrParams::cfr_plus(),
            Self::HsDcfr15 | Self::HsDcfr30 => {
                // Zhang, McAleer, and Sandholm (AAAI 2026), equation 4.
                let fraction = iteration as f64 / horizon as f64;
                let gamma = if matches!(self, Self::HsDcfr15) {
                    15.0
                } else {
                    30.0
                };
                DcfrParams {
                    alpha: 1.0 + 3.0 * fraction,
                    beta: -1.0 - 2.0 * fraction,
                    gamma: gamma - 5.0 * fraction,
                    ..DcfrParams::default()
                }
            }
        }
    }
}

impl Settings {
    pub fn memory_budget(&self) -> usize {
        self.memory_budget_mib.saturating_mul(MIB)
    }

    fn validate(&self) -> Result<(), String> {
        if !self.target_pct_pot.is_finite() || self.target_pct_pot < 0.0 {
            return Err("solve.target_pct_pot must be finite and nonnegative".into());
        }
        if self.max_iterations == 0 || self.audit_every == 0 {
            return Err("solve.max_iterations and solve.audit_every must be positive".into());
        }
        if self.threads == Some(0) || self.time_limit_ms == Some(0) {
            return Err("solve.threads and solve.time_limit_ms must be positive when set".into());
        }
        if self.memory_budget_mib == 0 {
            return Err("solve.memory_budget_mib must be positive".into());
        }
        Ok(())
    }
}

#[derive(Deserialize)]
#[serde(default, deny_unknown_fields)]
pub struct AutoSizing {
    pub candidates: Vec<f64>,
    pub keep: usize,
    pub pilot_iterations: u64,
    pub include_raises: bool,
}

impl Default for AutoSizing {
    fn default() -> Self {
        Self {
            candidates: vec![33.0, 60.0, 100.0],
            keep: 1,
            pilot_iterations: 8,
            include_raises: false,
        }
    }
}

impl AutoSizing {
    fn validate(&self) -> Result<(), String> {
        validate_sizes(&self.candidates, 5)?;
        if !(1..=2).contains(&self.keep) || self.candidates.len() < self.keep {
            return Err("auto.keep must be 1 or 2 and at most the number of candidates".into());
        }
        if self.pilot_iterations == 0 {
            return Err("auto.pilot_iterations must be positive".into());
        }
        Ok(())
    }
}

fn validate_sizes(sizes: &[f64], cap: usize) -> Result<(), String> {
    if sizes.len() > cap {
        return Err(format!(
            "at most {cap} percentages are allowed in one sizing menu"
        ));
    }
    for (index, &size) in sizes.iter().enumerate() {
        if !size.is_finite() || size <= 0.0 {
            return Err("bet and raise percentages must be positive and finite".into());
        }
        if sizes[..index].contains(&size) {
            return Err(format!("duplicate sizing {size}%"));
        }
    }
    Ok(())
}

fn validate_manual_sizings(sizings: &BetSizings) -> Result<(), String> {
    for player in [&sizings.oop, &sizings.ip] {
        for street in [&player.flop, &player.turn, &player.river] {
            for menu in [&street.bet, &street.raise, &street.donk] {
                validate_sizes(&menu.percents, 2)?;
            }
        }
    }
    Ok(())
}

impl Spot {
    pub fn open(path: &Path) -> Result<Self, String> {
        let text = std::fs::read_to_string(path)
            .map_err(|error| format!("cannot read {}: {error}", path.display()))?;
        toml::from_str(&text).map_err(|error| error.to_string())
    }

    pub fn engine_config(&self) -> Result<SolveConfig, String> {
        self.solve.validate()?;
        if !self.chip_unit.is_finite() || self.chip_unit < 0.000_01 {
            return Err("chip_unit must be finite and at least 0.00001".into());
        }
        for (name, amount) in [
            ("big_blind", self.big_blind),
            ("starting_pot", self.starting_pot),
            ("effective_stack", self.effective_stack),
        ] {
            let units = amount / self.chip_unit;
            if !units.is_finite()
                || units < 1.0
                || units > f64::from(i32::MAX)
                || (units - units.round()).abs() > 1e-6
            {
                return Err(format!(
                    "{name} must be a positive whole number of chip units"
                ));
            }
        }
        if self.effective_stack / self.big_blind > 100.0 + 1e-9 {
            return Err("effective_stack must be at most 100 big blinds".into());
        }
        let manual = self.betting.manual_sizings();
        validate_manual_sizings(&manual)?;
        let sizings = match &self.auto {
            None => manual,
            Some(auto) => {
                auto.validate()?;
                if self.betting.sizings.is_some() {
                    return Err(
                        "automatic sizing uses the common menu; remove betting.sizings".into(),
                    );
                }
                let raises = if auto.include_raises {
                    &auto.candidates
                } else {
                    &self.betting.raises
                };
                self.betting.common_sizings(&auto.candidates, raises)
            }
        };

        let config = SolveConfig {
            board: self.board.clone(),
            oop_range: self.oop_range.clone(),
            ip_range: self.ip_range.clone(),
            starting_pot: self.starting_pot,
            effective_stack: self.effective_stack,
            minimum_bet: self.big_blind,
            chip_unit: self.chip_unit,
            node_limit: Some(self.solve.memory_budget() / 384),
            raise_cap: self.betting.raise_cap.unwrap_or(u32::MAX),
            target_exploitability: self.solve.target_pct_pot,
            max_iterations: self.solve.max_iterations,
            sizings,
            rake: self.rake,
            ..SolveConfig::default()
        };
        config.validate()?;
        Ok(config)
    }
}

pub type Frequencies = BTreeMap<String, f64>;

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Lock {
    #[serde(default)]
    pub line: String,
    pub frequencies: Option<Frequencies>,
    #[serde(default)]
    pub combos: BTreeMap<String, Frequencies>,
}

pub fn parse_combo(text: &str) -> Result<(Card, Card), String> {
    let cards = cards::parse_cards(text)?;
    let [a, b] = cards.as_slice() else {
        return Err(format!("{text:?} must name exactly two hole cards"));
    };
    Ok(((*a).min(*b), (*a).max(*b)))
}

pub fn combo_name((a, b): (Card, Card)) -> String {
    format!("{}{}", cards::card_to_string(a), cards::card_to_string(b))
}

pub fn action_names(actions: &[Action]) -> Vec<String> {
    actions.iter().map(|action| action.label.token()).collect()
}

fn distribution(freqs: &Frequencies, actions: &[String]) -> Result<Vec<f64>, String> {
    let mut output = vec![0.0; actions.len()];
    for (name, &probability) in freqs {
        let index = actions.iter().position(|action| action == name);
        let Some(index) = index else {
            if probability == 0.0 {
                continue;
            }
            return Err(format!(
                "action {name:?} is unavailable; use {}",
                actions.join(", ")
            ));
        };
        if !probability.is_finite() || !(0.0..=1.0).contains(&probability) {
            return Err(format!("probability for {name:?} must be in [0, 1]"));
        }
        output[index] = probability;
    }
    let sum: f64 = output.iter().sum();
    if (sum - 1.0).abs() > 0.001 || sum <= 0.0 {
        return Err(format!("action probabilities must sum to 1, got {sum}"));
    }
    output
        .iter_mut()
        .for_each(|probability| *probability /= sum);
    Ok(output)
}

pub fn compile_locks(game: &NlheGame, locks: &[Lock]) -> Result<Vec<NodeLock>, String> {
    let mut seen = BTreeSet::new();
    locks
        .iter()
        .map(|lock| {
            let node = game.tree().resolve_line(&lock.line)?;
            if !seen.insert(node) {
                return Err(format!(
                    "decision {:?} is named by more than one lock",
                    lock.line
                ));
            }
            let NodeKind::Decision { player, actions } = &game.node_at(node).kind else {
                return Err(format!("line {:?} does not reach a decision", lock.line));
            };
            let actions = action_names(actions);
            let combos = game.live_combos(node, *player);
            let mut overrides = BTreeMap::new();
            for (name, freqs) in &lock.combos {
                let combo = parse_combo(name)?;
                if !combos.contains(&combo) {
                    return Err(format!("combo {name:?} is unavailable at {:?}", lock.line));
                }
                if overrides
                    .insert(combo, distribution(freqs, &actions)?)
                    .is_some()
                {
                    return Err(format!(
                        "combo {name:?} is locked more than once at {:?}",
                        lock.line
                    ));
                }
            }
            let base = lock
                .frequencies
                .as_ref()
                .map(|values| distribution(values, &actions))
                .transpose()?;
            if base.is_none() && combos.len() != overrides.len() {
                return Err(format!(
                    "lock {:?} must provide default frequencies or name every live combo",
                    lock.line
                ));
            }
            let mut strategy = vec![0.0; actions.len() * combos.len()];
            for (slot, combo) in combos.iter().enumerate() {
                let row = overrides
                    .get(combo)
                    .or(base.as_ref())
                    .expect("combo covered");
                for (index, &p) in row.iter().enumerate() {
                    strategy[index * combos.len() + slot] = p;
                }
            }
            Ok(NodeLock {
                line: lock.line.clone(),
                player: *player,
                freqs: None,
                strategy: Some(strategy),
            })
        })
        .collect()
}

pub fn path_nodes(tree: &GameTree, line: &str) -> Result<Vec<u32>, String> {
    let mut path = vec![tree.root()];
    if line.trim().is_empty() {
        return Ok(path);
    }
    let mut prefix = String::new();
    for token in line.split(',') {
        if !prefix.is_empty() {
            prefix.push(',');
        }
        prefix.push_str(token.trim());
        path.push(tree.resolve_line(&prefix)?);
    }
    Ok(path)
}
