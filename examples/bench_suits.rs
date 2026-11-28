//! Compare physical and suit-reused training with the same physical audit.
use std::path::Path;
use std::time::Instant;

use engine::br::{best_response_value, expected_value};
use engine::cfr::Solver;
use engine::game::Game;
use engine::nlhe::NlheGame;
use serde_json::json;

#[allow(dead_code)]
#[path = "../src/spot.rs"]
mod spot;

fn audit(solver: &Solver<NlheGame>) -> ([f64; 2], f64) {
    let game = solver.game();
    let profile = solver.average();
    let (oop, ip) = rayon::join(
        || best_response_value(game, 0, &profile),
        || best_response_value(game, 1, &profile),
    );
    let br = [f64::from(oop), f64::from(ip)];
    let profile_sum = if game.zero_sum() {
        0.0
    } else {
        let (oop, ip) = rayon::join(
            || expected_value(game, 0, &profile),
            || expected_value(game, 1, &profile),
        );
        f64::from(oop) + f64::from(ip)
    };
    (
        br,
        50.0 * (br.iter().sum::<f64>() - profile_sum) / f64::from(game.root_pot()),
    )
}

fn main() -> Result<(), String> {
    let mut args = std::env::args().skip(1);
    let usage = "usage: bench_suits <spot.toml> <physical|reuse> <sweep-cap> <audit-every>";
    let path = args.next().ok_or(usage)?;
    let mode = args.next().ok_or(usage)?;
    let positive = |value: Option<String>| {
        value
            .and_then(|v| v.parse::<u64>().ok())
            .filter(|&n| n > 0)
            .ok_or(usage)
    };
    let cap = positive(args.next())?;
    let interval = positive(args.next())?;
    let spot = spot::Spot::open(Path::new(&path))?;
    let config = spot.engine_config()?;
    let start = Instant::now();
    let mut game = NlheGame::new(&config)?;
    game.replace_locks(&spot::compile_locks(&game, &spot.locks)?)?;
    let game_ms = start.elapsed().as_secs_f64() * 1000.0;
    let allocate = Instant::now();
    let storage = spot.solve.memory.mode();
    let mut solver = match mode.as_str() {
        "physical" => Solver::new_with_storage(game, storage),
        "reuse" => Solver::new_with_suit_reuse(game, storage),
        _ => return Err(usage.into()),
    };
    let allocate_ms = allocate.elapsed().as_secs_f64() * 1000.0;
    let mut train_ms = 0.0;
    let mut audit_ms = 0.0;
    let mut half_pct_ms = None;
    let (best_response_chips, gap) = loop {
        let training = Instant::now();
        let ns = (cap - solver.iterations()).min(interval);
        for _ in 0..ns {
            let p = spot
                .solve
                .algorithm
                .params(&config, solver.iterations() + 1, cap);
            solver.run(1, &p, 0, |_, _, _| {});
        }
        train_ms += training.elapsed().as_secs_f64() * 1000.0;
        let audit_start = Instant::now();
        let (br, gap) = audit(&solver);
        audit_ms += audit_start.elapsed().as_secs_f64() * 1000.0;
        if gap <= 0.5 {
            half_pct_ms.get_or_insert(start.elapsed().as_secs_f64() * 1000.0);
        }
        if gap <= spot.solve.target_pct_pot || solver.iterations() == cap {
            break (br, gap);
        }
    };
    let elapsed_ms = start.elapsed().as_secs_f64() * 1000.0;
    let rss_kib = std::fs::read_to_string("/proc/self/status")
        .ok()
        .and_then(|status| {
            status.lines().find_map(|line| {
                line.strip_prefix("VmHWM:")?
                    .split_whitespace()
                    .next()?
                    .parse::<u64>()
                    .ok()
            })
        });
    println!(
        "{}",
        json!({
            "spot": path, "mode": mode, "cap": cap, "audit_every": interval,
            "sweeps": solver.iterations(), "public_nodes": solver.game().num_nodes(),
            "training_suit_permutations": solver.training_suit_permutations(),
            "storage_bytes": solver.storage_bytes(), "suit_plan_bytes": solver.suit_plan_bytes(),
            "game_ms": game_ms, "allocate_ms": allocate_ms,
            "training_ms": train_ms, "audit_ms": audit_ms, "elapsed_ms": elapsed_ms,
            "first_0_5_ms": half_pct_ms, "best_response_chips": best_response_chips,
            "exploitability_pct_pot": gap, "peak_rss_kib": rss_kib,
        })
    );
    Ok(())
}
