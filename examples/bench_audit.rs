use std::path::Path;
use std::process::ExitCode;
use std::time::Instant;

use engine::br::{UniformProfile, best_response_value, expected_value};
use engine::game::Game;
use engine::nlhe::NlheGame;
use serde_json::json;

#[allow(dead_code)]
#[path = "../src/spot.rs"]
mod spot;

fn benchmark() -> Result<(), String> {
    let mut args = std::env::args().skip(1);
    let path = args.next().ok_or(
        "usage: cargo run --release --example bench_audit -- <spot.toml> [runout-cache-MiB]",
    )?;
    let cache_mib = args.next().map_or(Ok(0usize), |value| {
        value
            .parse()
            .map_err(|_| "expected the cache budget in MiB")
    })?;
    let spot = spot::Spot::open(Path::new(&path))?;
    let started = Instant::now();
    let mut game = NlheGame::new(&spot.engine_config()?)?;
    game.replace_locks(&spot::compile_locks(&game, &spot.locks)?)?;
    let cache_started = Instant::now();
    let matrix_bytes = game.cache_allin_runouts(cache_mib.saturating_mul(1024 * 1024));
    let cache_ms = cache_started.elapsed().as_secs_f64() * 1000.0;
    let build_ms = started.elapsed().as_secs_f64() * 1000.0;
    let profile = UniformProfile(&game);
    let mut samples = Vec::new();
    let mut best_responses = [0.0; 2];
    let mut mean_gain = 0.0;
    for _ in 0..3 {
        let started = Instant::now();
        let (left, right) = rayon::join(
            || best_response_value(&game, 0, &profile),
            || best_response_value(&game, 1, &profile),
        );
        best_responses = [f64::from(left), f64::from(right)];
        let profile_sum = if game.zero_sum() {
            0.0
        } else {
            let (left, right) = rayon::join(
                || expected_value(&game, 0, &profile),
                || expected_value(&game, 1, &profile),
            );
            f64::from(left) + f64::from(right)
        };
        mean_gain = (best_responses.iter().sum::<f64>() - profile_sum) * 0.5;
        samples.push(started.elapsed().as_secs_f64() * 1000.0);
    }
    let peak_rss_kib = std::fs::read_to_string("/proc/self/status")
        .ok()
        .and_then(|status| {
            status.lines().find_map(|line| {
                line.strip_prefix("VmHWM:")?
                    .split_whitespace()
                    .next()?
                    .parse::<usize>()
                    .ok()
            })
        });
    println!(
        "{}",
        json!({
            "case": path,
            "build_ms": build_ms,
            "cache_ms": cache_ms,
            "matrix_bytes": matrix_bytes,
            "audit_samples_ms": samples,
            "best_response_chips": best_responses,
            "exploitability_pct_pot": 100.0 * mean_gain / f64::from(game.root_pot()),
            "public_nodes": game.num_nodes(),
            "decision_nodes": game.tree().counts().decision,
            "peak_rss_kib": peak_rss_kib
        })
    );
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
