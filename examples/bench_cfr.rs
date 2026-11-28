//! Compare fixed-iteration CFR+, its delayed average, and DCFR on the same tree.
use std::path::Path;
use std::time::Instant;

use engine::cfr::{DcfrParams, Solver};
use engine::nlhe::NlheGame;
use serde_json::json;

#[allow(dead_code)]
#[path = "../src/spot.rs"]
mod spot;

fn main() -> Result<(), String> {
    let mut args = std::env::args().skip(1);
    let usage = "usage: bench_cfr <spot.toml> <sweeps> [cfr-plus-delay or dcfr]";
    let path = args.next().ok_or(usage)?;
    let sweeps = args
        .next()
        .ok_or(usage)?
        .parse::<u64>()
        .map_err(|_| usage)?;
    if sweeps == 0 {
        return Err("sweeps must be positive".into());
    }
    let mode = args.next().unwrap_or_else(|| "dcfr".to_owned());
    let spot = spot::Spot::open(Path::new(&path))?;
    let config = spot.engine_config()?;
    let params = if mode == "dcfr" {
        DcfrParams::from_config(&config)
    } else {
        let delay = mode.parse::<u64>().map_err(|_| usage)?;
        if delay >= sweeps {
            return Err("the final audit requires at least one sweep in the average".into());
        }
        DcfrParams::cfr_plus_with_delay(delay)
    };
    let start = Instant::now();
    let mut game = NlheGame::new(&config)?;
    game.replace_locks(&spot::compile_locks(&game, &spot.locks)?)?;
    let mut solver = Solver::new(game);
    let compiled = start.elapsed();
    let start = Instant::now();
    solver.run(sweeps, &params, 0, |_, _, _| {});
    let training = start.elapsed();
    let start = Instant::now();
    let result = solver.exploitability();
    println!(
        "{}",
        json!({
            "path": path, "mode": mode, "sweeps": sweeps,
            "build_ms": compiled.as_secs_f64() * 1000.0,
            "training_ms": training.as_secs_f64() * 1000.0,
            "audit_ms": start.elapsed().as_secs_f64() * 1000.0,
            "exploitability_pct_pot": f64::from(result.pct_of_pot) * 0.5,
            "best_response_chips": result.br,
        })
    );
    Ok(())
}
