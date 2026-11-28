//! Measures a restricted action set against the original Hold'em tree.
use std::path::Path;
use std::process::ExitCode;
use std::time::Instant;

use engine::br::{
    StrategyProfile, best_response_value, best_response_with_action_values, expected_value,
};
use engine::cfr::{DcfrParams, Solver};
use engine::game::{ChanceEdge, Game, NodeInfo};
use engine::nlhe::NlheGame;
use engine::tree::{ActionLabel, NodeKind};
use serde_json::json;

#[allow(dead_code)]
#[path = "../src/spot.rs"]
mod spot;

type ActionMask = u16;

fn actions(mask: ActionMask) -> impl DoubleEndedIterator<Item = usize> {
    (0..ActionMask::BITS as usize).filter(move |&action| mask & (1 << action) != 0)
}

struct Restricted<'a> {
    full: &'a NlheGame,
    support: &'a [ActionMask],
    live: Vec<bool>,
}

impl<'a> Restricted<'a> {
    fn new(full: &'a NlheGame, support: &'a [ActionMask]) -> Self {
        let mut live = vec![false; full.num_nodes()];
        let mut stack = vec![full.root()];
        while let Some(node) = stack.pop() {
            live[node as usize] = true;
            match full.node(node) {
                NodeInfo::Terminal => {}
                NodeInfo::Chance { num_outcomes } => {
                    stack.extend((0..num_outcomes).map(|i| full.chance_outcome(node, i).child));
                }
                NodeInfo::Decision { player, .. } => {
                    let combos = full.combo_count(node, player);
                    let lock = full.locked_strategy(node);
                    for action in actions(support[node as usize]) {
                        if lock.is_some_and(|p| {
                            p[action * combos..(action + 1) * combos]
                                .iter()
                                .all(|&v| v == 0.0)
                        }) {
                            continue;
                        }
                        stack.push(full.child(node, action));
                    }
                }
            }
        }
        Self {
            full,
            support,
            live,
        }
    }
}

impl Game for Restricted<'_> {
    fn root(&self) -> u32 {
        self.full.root()
    }
    fn num_nodes(&self) -> usize {
        self.full.num_nodes()
    }
    fn node(&self, node: u32) -> NodeInfo {
        if !self.live[node as usize] {
            // The solver scans arena indices when it allocates, even outside its subtree.
            return NodeInfo::Terminal;
        }
        match self.full.node(node) {
            NodeInfo::Decision { player, .. } => NodeInfo::Decision {
                player,
                num_actions: self.support[node as usize].count_ones() as usize,
            },
            kind => kind,
        }
    }
    fn child(&self, node: u32, action: usize) -> u32 {
        let original = actions(self.support[node as usize]).nth(action).unwrap();
        self.full.child(node, original)
    }
    fn combo_count(&self, node: u32, player: u8) -> usize {
        self.full.combo_count(node, player)
    }
    fn root_weights(&self, player: u8) -> &[f32] {
        self.full.root_weights(player)
    }
    fn chance_outcome(&self, node: u32, outcome: usize) -> ChanceEdge<'_> {
        self.full.chance_outcome(node, outcome)
    }
    fn terminal_utility(&self, node: u32, hero: u8, reach: &[f32], out: &mut [f32]) {
        debug_assert!(self.live[node as usize]);
        self.full.terminal_utility(node, hero, reach, out);
    }
    fn normalizer(&self) -> f32 {
        self.full.normalizer()
    }
    fn root_pot(&self) -> f32 {
        self.full.root_pot()
    }
    fn zero_sum(&self) -> bool {
        self.full.zero_sum()
    }
    fn locked_strategy(&self, node: u32) -> Option<&[f32]> {
        self.full.locked_strategy(node)
    }
}

struct Lifted<'a, 'g>(&'a Solver<Restricted<'g>>);

impl StrategyProfile for Lifted<'_, '_> {
    fn strategy_into(&self, node: u32, out: &mut [f32]) {
        let game = self.0.game();
        let NodeInfo::Decision {
            player,
            num_actions,
        } = game.full.node(node)
        else {
            unreachable!();
        };
        if let Some(lock) = game.locked_strategy(node) {
            out.copy_from_slice(lock);
            return;
        }
        let mask = game.support[node as usize];
        let combos = game.combo_count(node, player);
        let count = mask.count_ones() as usize;
        if game.live[node as usize] {
            self.0
                .average_strategy_into(node, &mut out[..count * combos]);
            for (dense, original) in (0..count).rev().zip(actions(mask).rev()) {
                out.copy_within(dense * combos..(dense + 1) * combos, original * combos);
            }
            for action in 0..num_actions {
                if mask & (1 << action) == 0 {
                    out[action * combos..(action + 1) * combos].fill(0.0);
                }
            }
        } else {
            out.fill(0.0);
            for action in actions(mask) {
                out[action * combos..(action + 1) * combos].fill(1.0 / count as f32);
            }
        }
    }
}

fn choose_support(full: &NlheGame, initial: &str) -> Result<Vec<ActionMask>, String> {
    if !matches!(initial, "jam" | "one" | "full") {
        return Err("initial action support must be jam, one, or full".into());
    }
    (0..full.num_nodes() as u32)
        .map(|node| {
            let NodeKind::Decision { actions, .. } = &full.node_at(node).kind else {
                return Ok(0);
            };
            if actions.len() >= ActionMask::BITS as usize {
                return Err("benchmark supports at most 15 actions at a node".into());
            }
            if initial == "full" || full.locked_strategy(node).is_some() {
                return Ok((1 << actions.len()) - 1);
            }
            let mut ordinary = 0;
            let mut mask = 0;
            for (index, action) in actions.iter().enumerate() {
                if matches!(action.label, ActionLabel::Bet(_) | ActionLabel::Raise(_)) {
                    ordinary += 1;
                    if initial == "jam" || ordinary > 1 {
                        continue;
                    }
                }
                mask |= 1 << index;
            }
            Ok(mask)
        })
        .collect()
}

fn audit(full: &NlheGame, hero: u8, profile: &Lifted<'_, '_>, additions: &mut [ActionMask]) -> f32 {
    let support = profile.0.game().support;
    best_response_with_action_values(full, hero, profile, &mut |node, values| {
        let combos = full.combo_count(node, hero);
        if combos == 0 {
            return;
        }
        let active = support[node as usize];
        let omitted = ((1 << (values.len() / combos)) - 1) & !active;
        if omitted == 0 {
            return;
        }
        for combo in 0..combos {
            let best_active = actions(active)
                .map(|action| values[action * combos + combo])
                .fold(f32::NEG_INFINITY, f32::max);
            for action in actions(omitted & !additions[node as usize]) {
                if values[action * combos + combo] > best_active {
                    additions[node as usize] |= 1 << action;
                }
            }
            if additions[node as usize] == omitted {
                break;
            }
        }
    })
}

fn benchmark() -> Result<(), String> {
    let mut args = std::env::args().skip(1);
    let path = args.next().ok_or(
        "usage: cargo run --release --example bench_support -- <spot.toml> [sweeps] [stages] [jam|one|full] [runout-cache-MiB] [gap]",
    )?;
    let positive = |value: Option<String>, default| {
        value.map_or(Ok(default), |value| {
            value
                .parse::<u64>()
                .ok()
                .filter(|&n| n > 0)
                .ok_or("expected a positive integer")
        })
    };
    let passes = positive(args.next(), 12)?;
    let stages = positive(args.next(), 3)?;
    let initial = args.next().unwrap_or_else(|| "jam".to_owned());
    let cache_mib = args.next().map_or(Ok(0usize), |value| {
        value
            .parse()
            .map_err(|_| "expected the cache budget in MiB")
    })?;
    let measure_gap = args.next().as_deref() == Some("gap");
    let spot = spot::Spot::open(Path::new(&path))?;
    let config = spot.engine_config()?;
    let params = DcfrParams::from_config(&config);
    let start = Instant::now();
    let mut full = NlheGame::new(&config)?;
    full.replace_locks(&spot::compile_locks(&full, &spot.locks)?)?;
    let matrix_bytes = full.cache_allin_runouts(cache_mib.saturating_mul(1024 * 1024));
    let mut support = choose_support(&full, &initial)?;
    let build_ms = start.elapsed().as_secs_f64() * 1000.0;
    let mut left = vec![0; full.num_nodes()];
    let mut right = left.clone();
    let mut stage = 0;
    while stage < stages {
        let prepare = Instant::now();
        let restricted = Restricted::new(&full, &support);
        let live = restricted.live.iter().filter(|&&node| node).count();
        let mut solver = Solver::new(restricted);
        let prepare_ms = prepare.elapsed().as_secs_f64() * 1000.0;
        loop {
            stage += 1;
            let training = Instant::now();
            solver.run(passes, &params, 0, |_, _, _| {});
            let training_ms = training.elapsed().as_secs_f64() * 1000.0;
            let profile = Lifted(&solver);
            let auditing = Instant::now();
            let (br0, br1) = rayon::join(
                || audit(&full, 0, &profile, &mut left),
                || audit(&full, 1, &profile, &mut right),
            );
            let profile_sum = if full.zero_sum() {
                0.0
            } else {
                let (ev0, ev1) = rayon::join(
                    || expected_value(&full, 0, &profile),
                    || expected_value(&full, 1, &profile),
                );
                f64::from(ev0) + f64::from(ev1)
            };
            let audit_ms = auditing.elapsed().as_secs_f64() * 1000.0;
            let added = left
                .iter()
                .zip(&right)
                .map(|(&l, &r)| (l | r).count_ones())
                .sum::<u32>();
            let storage_bytes = solver.storage_bytes();
            let exploitability =
                50.0 * (f64::from(br0) + f64::from(br1) - profile_sum) / f64::from(full.root_pot());
            let restricted_gap = measure_gap.then(|| {
                let game = solver.game();
                let strategy = solver.average();
                let (s0, s1) = rayon::join(
                    || best_response_value(game, 0, &strategy),
                    || best_response_value(game, 1, &strategy),
                );
                50.0 * (f64::from(s0) + f64::from(s1) - profile_sum) / f64::from(full.root_pot())
            });
            println!(
                "{}",
                json!({
                    "case": path, "initial": initial, "stage": stage, "passes": passes,
                    "passes_since_reset": solver.iterations(), "build_ms": build_ms,
                    "prepare_ms": prepare_ms, "training_ms": training_ms, "audit_ms": audit_ms,
                    "elapsed_ms": start.elapsed().as_secs_f64() * 1000.0,
                    "live_public_nodes": live, "public_nodes": full.num_nodes(),
                    "storage_bytes": storage_bytes, "matrix_bytes": matrix_bytes,
                    "best_response_chips": [br0, br1],
                    "exploitability_pct_pot": exploitability, "actions_to_add": added,
                    "restricted_exploitability_pct_pot": restricted_gap,
                })
            );
            if stage == stages || exploitability <= 0.1 {
                return Ok(());
            }
            if added > 0 {
                break;
            }
        }
        drop(solver);
        for ((mask, l), r) in support.iter_mut().zip(&mut left).zip(&mut right) {
            *mask |= *l | *r;
            *l = 0;
            *r = 0;
        }
    }
    Ok(())
}

fn main() -> ExitCode {
    match benchmark() {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("{error}");
            ExitCode::FAILURE
        }
    }
}
