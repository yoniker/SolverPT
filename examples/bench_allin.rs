use std::cmp::Ordering;
use std::hint::black_box;
use std::path::Path;
use std::process::ExitCode;
use std::time::Instant;

use engine::br::{UniformProfile, subtree_values};
use engine::cards::{Card, card_mask, mask_of};
use engine::evaluator::eval7;
use engine::game::Game;
use engine::nlhe::NlheGame;
use serde_json::json;

#[allow(dead_code)]
#[path = "../src/spot.rs"]
mod spot;

fn rank(cards: (Card, Card), board: &[Card; 5], blocked: u64) -> Option<u32> {
    if (card_mask(cards.0) | card_mask(cards.1)) & blocked != 0 {
        return None;
    }
    Some(eval7(&[
        cards.0, cards.1, board[0], board[1], board[2], board[3], board[4],
    ]))
}

fn runout_matrix(board: &[Card; 3], left: &[(Card, Card)], right: &[(Card, Card)]) -> Vec<i16> {
    let make_masks = |hands: &[(Card, Card)]| {
        hands
            .iter()
            .map(|&(a, b)| card_mask(a) | card_mask(b))
            .collect::<Vec<_>>()
    };
    let l_ids = make_masks(left);
    let r_ids = make_masks(right);
    let blocked = mask_of(board);
    let candidates: Vec<_> = (0..52).filter(|&c| card_mask(c) & blocked == 0).collect();
    let mut scores = vec![0i16; left.len() * right.len()];
    let mut left_ranks = vec![None; left.len()];
    let mut right_ranks = vec![None; right.len()];
    for (i, &turn) in candidates.iter().enumerate() {
        for &river in &candidates[i + 1..] {
            let cards = [board[0], board[1], board[2], turn, river];
            let mask = blocked | card_mask(turn) | card_mask(river);
            for (result, &hand) in left_ranks.iter_mut().zip(left) {
                *result = rank(hand, &cards, mask);
            }
            for (result, &hand) in right_ranks.iter_mut().zip(right) {
                *result = rank(hand, &cards, mask);
            }
            for (i, a) in left_ranks.iter().enumerate() {
                let Some(a) = a else {
                    continue;
                };
                let row = &mut scores[i * right.len()..(i + 1) * right.len()];
                for ((s, b), &mask_b) in row.iter_mut().zip(&right_ranks).zip(&r_ids) {
                    if l_ids[i] & mask_b != 0 {
                        continue;
                    }
                    if let Some(b) = b {
                        *s += match a.cmp(b) {
                            Ordering::Less => -1,
                            Ordering::Equal => 0,
                            Ordering::Greater => 1,
                        };
                    }
                }
            }
        }
    }
    scores
}

fn measure() -> Result<(), String> {
    let path = std::env::args()
        .nth(1)
        .ok_or("usage: cargo run --release --example bench_allin -- <flop.toml>")?;
    let spot = spot::Spot::open(Path::new(&path))?;
    let cfg = spot.engine_config()?;
    let board: [Card; 3] = cfg
        .board_cards()?
        .try_into()
        .map_err(|_| "the payoff comparison needs a three-card flop")?;
    if cfg.rake.percent != 0.0 {
        return Err("the payoff comparison needs a rake-free game".into());
    }
    let game = NlheGame::new(&cfg)?;
    let node = game.tree().resolve_line("allin,call")?;
    let left = game.live_combos(node, 0);
    let right = game.live_combos(node, 1);
    let build = Instant::now();
    let scores = runout_matrix(&board, left, right);
    let prepare_ms = build.elapsed().as_secs_f64() * 1000.0;
    let profile = UniformProfile(&game);
    // Fixing both private hands leaves 45 * 44 / 2 equally likely unordered
    // runouts. A win or loss pays plus or minus half of the all-in pot.
    let factor = (game.node_at(node).pot / 2.0 / 990.0) as f32;
    let mut out = vec![0.0; left.len()];
    let mut cached = out.clone();
    let mut max_error = 0.0f32;
    let mut walk_time = 0.0;
    let mut cached_time = 0.0;
    for step in 0..64 {
        let weights: Vec<_> = game
            .root_weights(1)
            .iter()
            .enumerate()
            .map(|(index, &w)| w * (0.125 + ((index * 41 + step * 53) % 997) as f32 / 997.0))
            .collect();
        let start = Instant::now();
        subtree_values(&game, node, 0, &profile, &weights, false, &mut out);
        black_box(&out);
        walk_time += start.elapsed().as_secs_f64();
        let start = Instant::now();
        for (result, row) in cached.iter_mut().zip(scores.chunks_exact(right.len())) {
            *result = row
                .iter()
                .zip(&weights)
                .map(|(&count, &w)| f32::from(count) * w)
                .sum::<f32>()
                * factor;
        }
        black_box(&cached);
        cached_time += start.elapsed().as_secs_f64();
        let mass = weights.iter().sum::<f32>();
        for (&a, &b) in out.iter().zip(&cached) {
            max_error = max_error.max((a - b).abs() / mass);
        }
    }
    if f64::from(max_error) > game.node_at(node).pot * 1e-6 {
        return Err(format!(
            "payoff matrices disagree by {max_error} chips per opponent weight"
        ));
    }
    println!(
        "{}",
        json!({
            "case":path,"hands":[left.len(),right.len()],"prepare_ms":prepare_ms,
            "matrix_bytes":scores.len()*2,"mean_enum_ms":walk_time*1000.0/64.0,
            "mean_matrix_ms":cached_time*1000.0/64.0,"max_abs_chips_per_opp_weight":max_error
        })
    );
    Ok(())
}

fn main() -> ExitCode {
    match measure() {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("{error}");
            ExitCode::FAILURE
        }
    }
}
