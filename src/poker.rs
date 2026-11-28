use std::time::{Duration, Instant};

use engine::br;
use engine::cards;
use engine::cfr::Solver;
use engine::game::{Game, NodeInfo};
use engine::nlhe::NlheGame;
use engine::tree::{NO_CHILD, NodeKind, Terminal};
use serde::Serialize;

use crate::sizing::{self, SizingReport};
use crate::spot::{
    Algorithm, Lock, MIB, Memory, Settings, Spot, action_names, combo_name, compile_locks,
    parse_combo, path_nodes,
};

#[derive(Clone, Serialize)]
struct Audit {
    best_response_ev_chips: [f64; 2],
    mean_best_response_gain_chips: f64,
    exploitability_pct_pot: f64,
}

fn audit(solver: &Solver<NlheGame>) -> Result<Audit, String> {
    let game = solver.game();
    let policy = solver.average();
    let (oop, ip) = rayon::join(
        || br::best_response_value(game, 0, &policy),
        || br::best_response_value(game, 1, &policy),
    );
    let br = [f64::from(oop), f64::from(ip)];
    let profile_sum = if game.zero_sum() {
        0.0
    } else {
        let (oop, ip) = rayon::join(
            || br::expected_value(game, 0, &policy),
            || br::expected_value(game, 1, &policy),
        );
        f64::from(oop) + f64::from(ip)
    };
    let gap = (br[0] + br[1] - profile_sum) * 0.5;
    if !gap.is_finite() || gap < -(f64::from(game.root_pot()) * 1e-4) {
        return Err("the full-tree audit returned an invalid best-response gap".into());
    }
    let mean = gap.max(0.0);
    Ok(Audit {
        best_response_ev_chips: br,
        mean_best_response_gain_chips: mean,
        exploitability_pct_pot: 100.0 * mean / f64::from(game.root_pot()),
    })
}

#[derive(Clone, Copy, Serialize)]
#[serde(rename_all = "snake_case")]
enum Stop {
    Target,
    IterationLimit,
    TimeLimit,
}

#[derive(Serialize)]
pub struct Report {
    #[serde(flatten)]
    audit: Audit,
    pub reached_target: bool,
    algorithm: Algorithm,
    target_pct_pot: f64,
    stop: Stop,
    iterations: u64,
    reused_profile: bool,
    build_ms: f64,
    elapsed_ms: f64,
    audit_ms: f64,
    first_target_0_5_ms: Option<f64>,
    first_target_0_3_ms: Option<f64>,
    first_target_0_1_ms: Option<f64>,
    decision_nodes: usize,
    public_nodes: usize,
    locked_nodes: usize,
    storage_bytes: usize,
    peak_rss_kib: Option<usize>,
}

#[derive(Default)]
struct Milestones {
    audit_elapsed: Duration,
    half_percent_ms: Option<f64>,
    three_tenths_percent_ms: Option<f64>,
    tenth_percent_ms: Option<f64>,
}

impl Milestones {
    fn measure(&mut self, solver: &Solver<NlheGame>, started: Instant) -> Result<Audit, String> {
        let audit_start = Instant::now();
        let audit = audit(solver)?;
        self.audit_elapsed += audit_start.elapsed();
        let elapsed = milliseconds(started.elapsed());
        if audit.exploitability_pct_pot <= 0.5 {
            self.half_percent_ms.get_or_insert(elapsed);
        }
        if audit.exploitability_pct_pot <= 0.3 {
            self.three_tenths_percent_ms.get_or_insert(elapsed);
        }
        if audit.exploitability_pct_pot <= 0.1 {
            self.tenth_percent_ms.get_or_insert(elapsed);
        }
        Ok(audit)
    }
}

fn milliseconds(duration: Duration) -> f64 {
    duration.as_secs_f64() * 1_000.0
}

fn peak_rss_kib() -> Option<usize> {
    std::fs::read_to_string("/proc/self/status")
        .ok()?
        .lines()
        .find_map(|line| {
            line.strip_prefix("VmHWM:")?
                .split_whitespace()
                .next()?
                .parse()
                .ok()
        })
}

fn allocated_solver(game: NlheGame, settings: &Settings) -> Result<Solver<NlheGame>, String> {
    let entries: usize = (0..game.num_nodes() as u32)
        .filter_map(|node| match game.node(node) {
            NodeInfo::Decision {
                player,
                num_actions,
            } => Some(num_actions * game.combo_count(node, player)),
            _ => None,
        })
        .sum();
    let storage = entries.saturating_mul(settings.memory.bytes_per_entry());
    let scale_bytes = if matches!(settings.memory, Memory::I16) {
        8
    } else {
        0
    };
    let estimate = storage
        .saturating_add(game.num_nodes().saturating_mul(128 + scale_bytes))
        .saturating_add(game.chance_map_bytes());
    if estimate > settings.memory_budget() || entries >= u32::MAX as usize {
        return Err(format!(
            "estimated solve allocation is {} MiB for {entries} strategy entries, exceeding the configured budget of {} MiB",
            estimate.div_ceil(MIB),
            settings.memory_budget_mib
        ));
    }
    Ok(Solver::new_with_storage(game, settings.memory.mode()))
}

fn elapsed_limit(settings: &Settings, started: Instant) -> bool {
    settings
        .time_limit_ms
        .is_some_and(|ms| started.elapsed() >= Duration::from_millis(ms))
}

struct Completion {
    audit: Audit,
    stop: Stop,
    reused: bool,
    time: Milestones,
}

fn train(
    solver: &mut Solver<NlheGame>,
    settings: &Settings,
    started: Instant,
    try_reuse: bool,
) -> Result<Completion, String> {
    let mut time = Milestones::default();
    if try_reuse {
        let initial = time.measure(solver, started)?;
        if initial.exploitability_pct_pot <= settings.target_pct_pot {
            return Ok(Completion {
                audit: initial,
                stop: Stop::Target,
                reused: true,
                time,
            });
        }
        if elapsed_limit(settings, started) {
            return Ok(Completion {
                audit: initial,
                stop: Stop::TimeLimit,
                reused: true,
                time,
            });
        }
        solver.reset_training();
    }

    let mut next_audit = 1;
    loop {
        while solver.iterations() < next_audit.min(settings.max_iterations)
            && !elapsed_limit(settings, started)
        {
            let params = settings.algorithm.params(
                solver.game().config(),
                solver.iterations() + 1,
                settings.max_iterations,
            );
            solver.run(1, &params, 0, |_, _, _| {});
        }

        let measured = time.measure(solver, started)?;
        let stop = if measured.exploitability_pct_pot <= settings.target_pct_pot {
            Some(Stop::Target)
        } else if solver.iterations() == settings.max_iterations {
            Some(Stop::IterationLimit)
        } else if elapsed_limit(settings, started) {
            Some(Stop::TimeLimit)
        } else {
            None
        };
        if let Some(stop) = stop {
            return Ok(Completion {
                audit: measured,
                stop,
                reused: false,
                time,
            });
        }
        next_audit = solver
            .iterations()
            .saturating_add(solver.iterations().min(settings.audit_every));
    }
}

fn report(
    solver: &Solver<NlheGame>,
    settings: &Settings,
    started: Instant,
    build: Duration,
    done: Completion,
) -> Report {
    let game = solver.game();
    let counts = game.tree().counts();
    Report {
        reached_target: done.audit.exploitability_pct_pot <= settings.target_pct_pot,
        algorithm: settings.algorithm,
        audit: done.audit,
        target_pct_pot: settings.target_pct_pot,
        stop: done.stop,
        iterations: if done.reused { 0 } else { solver.iterations() },
        reused_profile: done.reused,
        build_ms: milliseconds(build),
        elapsed_ms: milliseconds(started.elapsed()),
        audit_ms: milliseconds(done.time.audit_elapsed),
        first_target_0_5_ms: done.time.half_percent_ms,
        first_target_0_3_ms: done.time.three_tenths_percent_ms,
        first_target_0_1_ms: done.time.tenth_percent_ms,
        decision_nodes: counts.decision,
        public_nodes: counts.total,
        locked_nodes: game.config().locks.len(),
        storage_bytes: solver.storage_bytes(),
        peak_rss_kib: peak_rss_kib(),
    }
}

pub struct Session {
    settings: Settings,
    solver: Solver<NlheGame>,
    locks: Vec<Lock>,
    pub report: Option<Report>,
    pub sizing: Option<SizingReport>,
}

impl Session {
    pub fn solve(spot: Spot) -> Result<Session, String> {
        let started = Instant::now();
        let config = spot.engine_config()?;
        let mut game = NlheGame::new(&config)?;
        let mut sizing = None;
        if let Some(auto) = &spot.auto {
            let locks = compile_locks(&game, &spot.locks)?;
            game.replace_locks(&locks)?;
            let mut pilot = allocated_solver(game, &spot.solve)?;
            while pilot.iterations() < auto.pilot_iterations && !elapsed_limit(&spot.solve, started)
            {
                let params = spot.solve.algorithm.params(
                    &config,
                    pilot.iterations() + 1,
                    auto.pilot_iterations,
                );
                pilot.run(1, &params, 0, |_, _, _| {});
            }
            let (tree, selection) = sizing::select(pilot, auto, &locks)?;
            sizing = Some(selection);
            game = NlheGame::from_tree(&config, tree)?;
        }
        game.replace_locks(&compile_locks(&game, &spot.locks)?)?;
        let mut solver = allocated_solver(game, &spot.solve)?;
        let build = started.elapsed();
        let done = train(&mut solver, &spot.solve, started, false)?;
        Ok(Self {
            report: Some(report(&solver, &spot.solve, started, build, done)),
            locks: spot.locks,
            sizing,
            settings: spot.solve,
            solver,
        })
    }

    pub fn replace_locks(&mut self, requested: Vec<Lock>) -> Result<(), String> {
        let started = Instant::now();
        let compiled = compile_locks(self.solver.game(), &requested)?;
        self.solver.replace_locks(&compiled)?;
        let build = started.elapsed();
        self.locks = requested;
        self.report = None;
        let done = train(&mut self.solver, &self.settings, started, true)?;
        self.report = Some(report(&self.solver, &self.settings, started, build, done));
        Ok(())
    }

    pub fn set_lock(&mut self, lock: Lock) -> Result<(), String> {
        let updated = self.locks_editing(&lock.line)?;
        self.replace_locks(updated.into_iter().chain([lock]).collect())
    }

    pub fn remove_lock(&mut self, line: &str) -> Result<(), String> {
        let updated = self.locks_editing(line)?;
        if updated.len() == self.locks.len() {
            return Err(format!("there is no nodelock at {line:?}"));
        }
        self.replace_locks(updated)
    }

    fn locks_editing(&self, line: &str) -> Result<Vec<Lock>, String> {
        let tree = self.solver.game().tree();
        let node = tree.resolve_line(line)?;
        Ok(self
            .locks
            .iter()
            .filter(|lock| tree.resolve_line(&lock.line).expect("saved lock resolves") != node)
            .cloned()
            .collect())
    }

    pub fn locks(&self) -> &[Lock] {
        &self.locks
    }

    pub fn inspect(&self, line: &str, selected: Option<&str>) -> Result<NodeReport, String> {
        if self.report.is_none() {
            return Err("the current strategy has no valid full-tree audit".into());
        }
        let game = self.solver.game();
        let path = path_nodes(game.tree(), line)?;
        let node_id = *path.last().expect("path includes root");
        let node = game.node_at(node_id);
        let mut board = game.tree().board().to_vec();
        for pair in path.windows(2) {
            if let NodeKind::Chance { child_for_card, .. } = &game.node_at(pair[0]).kind {
                let card = child_for_card
                    .iter()
                    .position(|&next| next == pair[1])
                    .expect("resolved deal");
                board.push(card as cards::Card);
            }
        }
        let details = match &node.kind {
            NodeKind::Decision { player, actions } => {
                let combos = game.live_combos(node_id, *player);
                let requested = selected.map(parse_combo).transpose()?;
                if requested.is_some_and(|hand| !combos.contains(&hand)) {
                    return Err(format!(
                        "combo {:?} is unavailable at {line:?}",
                        selected.unwrap()
                    ));
                }
                let strategy = self.solver.average_strategy(node_id);
                let rows = combos
                    .iter()
                    .enumerate()
                    .filter(|(_, hand)| requested.is_none_or(|want| want == **hand))
                    .map(|(slot, &hand)| ComboRow {
                        combo: combo_name(hand),
                        probabilities: (0..actions.len())
                            .map(|action| strategy[action * combos.len() + slot])
                            .collect(),
                    })
                    .collect();
                Details::Decision {
                    actor: seat(*player),
                    actions: action_names(actions),
                    locked: game.locked_strategy(node_id).is_some(),
                    combos: rows,
                }
            }
            NodeKind::Chance { child_for_card, .. } => {
                reject_combo(selected)?;
                Details::Deal {
                    cards: child_for_card
                        .iter()
                        .enumerate()
                        .filter(|(_, node)| **node != NO_CHILD)
                        .map(|(card, _)| cards::card_to_string(card as cards::Card))
                        .collect(),
                }
            }
            NodeKind::Terminal(Terminal::Fold { folder, .. }) => {
                reject_combo(selected)?;
                Details::Fold {
                    winner: seat(1 - *folder),
                }
            }
            NodeKind::Terminal(Terminal::Showdown { .. }) => {
                reject_combo(selected)?;
                Details::Showdown
            }
        };
        Ok(NodeReport {
            line: line.to_owned(),
            board: cards::cards_to_string(&board),
            street: node.street,
            pot: node.pot,
            stacks: node.stacks,
            details,
        })
    }
}

fn reject_combo(selected: Option<&str>) -> Result<(), String> {
    if selected.is_some() {
        return Err("a combo can only be inspected at a decision".into());
    }
    Ok(())
}

fn seat(player: u8) -> &'static str {
    if player == 0 { "oop" } else { "ip" }
}

#[derive(Serialize)]
pub struct NodeReport {
    line: String,
    board: String,
    street: engine::config::Street,
    pot: f64,
    stacks: [f64; 2],
    #[serde(flatten)]
    details: Details,
}

#[derive(Serialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
enum Details {
    Decision {
        actor: &'static str,
        actions: Vec<String>,
        locked: bool,
        combos: Vec<ComboRow>,
    },
    Deal {
        cards: Vec<String>,
    },
    Fold {
        winner: &'static str,
    },
    Showdown,
}

#[derive(Serialize)]
struct ComboRow {
    combo: String,
    probabilities: Vec<f32>,
}

#[cfg(test)]
mod tests {
    use super::*;

    fn solve(text: &str) -> Session {
        Session::solve(toml::from_str(text).unwrap()).unwrap()
    }

    fn lock(line: &str, action: &str, probability: f64) -> Lock {
        Lock {
            line: line.into(),
            frequencies: Some([(action.into(), probability)].into()),
            combos: Default::default(),
        }
    }

    #[test]
    fn re_solves_after_a_lock_and_reuses_a_certified_edit() {
        let mut session = solve(
            r#"
            board = "2s 3h 4d 6c 7c"
            oop_range = "AsAh,QsQh"
            ip_range = "KsKh"
            starting_pot = 20
            effective_stack = 10
            [betting]
            bets = []
            [solve]
            target_pct_pot = 0.05
            max_iterations = 1600
        "#,
        );
        let mut response = lock("allin", "fold", 0.25);
        response
            .frequencies
            .as_mut()
            .unwrap()
            .insert("call".into(), 0.75);
        session.set_lock(response.clone()).unwrap();
        let Details::Decision { combos, .. } = session.inspect("", None).unwrap().details else {
            panic!("expected a root decision");
        };
        let qq = combos
            .iter()
            .find(|row| parse_combo(&row.combo).unwrap() == parse_combo("QsQh").unwrap())
            .unwrap();
        let aa = combos
            .iter()
            .find(|row| parse_combo(&row.combo).unwrap() == parse_combo("AsAh").unwrap())
            .unwrap();
        assert!(qq.probabilities[0] > 0.995);
        assert!(aa.probabilities[1] > 0.995);
        assert!(session.report.as_ref().unwrap().reached_target);

        session.set_lock(response).unwrap();
        let report = session.report.as_ref().unwrap();
        assert!(report.reused_profile && report.iterations == 0);
        assert!(session.set_lock(lock("allin", "call", 0.4)).is_err());
        assert!(session.report.as_ref().unwrap().reused_profile);
        assert_eq!(session.locks().len(), 1);
        session.remove_lock("allin").unwrap();
        assert!(session.locks().is_empty());
        assert!(session.report.as_ref().unwrap().reached_target);
    }

    #[test]
    fn floors_bets_and_raises_at_the_holdem_minimum() {
        let session = solve(
            r#"
            board = "2s 3h 4d 6c 7c"
            oop_range = "AsAh"
            ip_range = "KsKh"
            starting_pot = 2
            effective_stack = 5
            chip_unit = 0.25
            [betting]
            bets = [10]
            raises = [1]
            [solve]
            max_iterations = 1
        "#,
        );
        let Details::Decision { actions, .. } = session.inspect("bet:1", None).unwrap().details
        else {
            panic!("expected a decision facing a one-blind bet");
        };
        assert_eq!(actions, ["fold", "call", "raise:2", "allin"]);
    }

    #[test]
    fn navigates_later_streets_and_audits_from_the_flop() {
        let mut session = solve(
            r#"
            board = "Qs Jh 2h"
            oop_range = "AcAd"
            ip_range = "KcKd"
            starting_pot = 6
            effective_stack = 97
            [betting]
            bets = []
            all_in = false
            [solve]
            max_iterations = 1
        "#,
        );
        let river = "check,check,4h,check,check,3h";
        session.set_lock(lock(river, "check", 1.0)).unwrap();
        let node = session.inspect(river, Some("AdAc")).unwrap();
        assert_eq!(node.board, "Qs Jh 2h 4h 3h");
        let Details::Decision { locked, combos, .. } = node.details else {
            panic!("expected a river decision");
        };
        assert!(locked);
        assert_eq!(combos[0].probabilities, [1.0]);
        assert!(
            session
                .report
                .as_ref()
                .unwrap()
                .audit
                .exploitability_pct_pot
                < 1e-5
        );
    }

    #[test]
    fn auto_sizing_keeps_the_action_named_by_a_combo_lock() {
        let session = solve(
            r#"
            board = "Ks 7d 2c 8h 3d"
            oop_range = "KK,A4s"
            ip_range = "TT"
            starting_pot = 10
            effective_stack = 20
            [auto]
            candidates = [33, 50, 100]
            keep = 1
            pilot_iterations = 2
            [solve]
            max_iterations = 16
            [[locks]]
            frequencies = { check = 1.0 }
            [locks.combos."Ad4d"]
            "bet:10" = 1.0
        "#,
        );
        let root = session.inspect("", Some("4dAd")).unwrap();
        let Details::Decision {
            actions,
            locked,
            combos,
            ..
        } = root.details
        else {
            panic!("expected the locked root");
        };
        assert!(locked);
        assert_eq!(actions, ["check", "bet:10", "allin"]);
        assert_eq!(combos[0].probabilities, [0.0, 1.0, 0.0]);
        let sizing = session.sizing.unwrap();
        assert!(sizing.retained_tree_nodes < sizing.candidate_tree_nodes);
    }

    #[test]
    fn subtracts_the_profile_payoff_when_rake_varies() {
        let session = solve(
            r#"
            board = "As Ks Qs Js Ts"
            oop_range = "AcAd"
            ip_range = "KhKd"
            starting_pot = 10
            effective_stack = 10
            [rake]
            percent = 5
            [betting]
            bets = []
            [solve]
            max_iterations = 500
        "#,
        );
        let audit = &session.report.as_ref().unwrap().audit;
        assert!(audit.exploitability_pct_pot < 0.1);
        assert!(
            audit
                .best_response_ev_chips
                .iter()
                .all(|&value| value < 0.0)
        );
    }
}
