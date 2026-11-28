//! Measures the EV and full-tree effect of one action at the root.
use std::path::Path;

use engine::br::{StrategyProfile, exploitability, visit_action_values};
use engine::cfr::{DcfrParams, Solver};
use engine::game::Game;
use engine::nlhe::NlheGame;
use engine::tree::NodeKind;
use serde_json::json;

#[allow(dead_code)]
#[path = "../src/spot.rs"]
mod spot;

struct OneAction<P> {
    base: P,
    root: u32,
    slot: usize,
    combos: usize,
    forced: usize,
}

impl<P: StrategyProfile> StrategyProfile for OneAction<P> {
    fn strategy_into(&self, node: u32, out: &mut [f32]) {
        self.base.strategy_into(node, out);
        if node == self.root {
            for (action, row) in out.chunks_exact_mut(self.combos).enumerate() {
                row[self.slot] = if action == self.forced { 1.0 } else { 0.0 };
            }
        }
    }
}

fn main() -> Result<(), String> {
    let mut args = std::env::args().skip(1);
    let usage =
        "usage: cargo run --release --example bench_explanation -- <spot.toml> <combo> <action>";
    let path = args.next().ok_or(usage)?;
    let hand = args.next().ok_or(usage)?;
    let action = args.next().ok_or(usage)?;
    let spot = spot::Spot::open(Path::new(&path))?;
    let config = spot.engine_config()?;
    let mut game = NlheGame::new(&config)?;
    game.replace_locks(&spot::compile_locks(&game, &spot.locks)?)?;
    let root = game.root();
    if game.locked_strategy(root).is_some() {
        return Err("the root must be unlocked for the action comparison".into());
    }
    let mut solver = Solver::new(game);
    let params = DcfrParams::from_config(&config);
    let mut result = solver.exploitability();
    while result.pct_of_pot as f64 * 0.5 > spot.solve.target_pct_pot
        && solver.iterations() < spot.solve.max_iterations
    {
        let sweeps = (spot.solve.max_iterations - solver.iterations()).min(spot.solve.audit_every);
        solver.run(sweeps, &params, 0, |_, _, _| {});
        result = solver.exploitability();
    }
    let game = solver.game();
    let NodeKind::Decision { player, actions } = &game.node_at(root).kind else {
        return Err("the root must be a decision".into());
    };
    let hero = *player;
    let actions: Vec<_> = actions.iter().map(|action| action.label.token()).collect();
    let forced = actions
        .iter()
        .position(|name| *name == action)
        .ok_or("action not at root")?;
    let wanted = spot::parse_combo(&hand)?;
    let combos = game.live_combos(root, hero);
    let slot = combos
        .iter()
        .position(|&hand| hand == wanted)
        .ok_or("combo not at root")?;
    let compatible = game.compatible_mass(root, hero, game.root_weights(1 - hero));
    if compatible[slot] <= 0.0 {
        return Err("the combo has no compatible opponent reach".into());
    }
    let weights: Vec<_> = game
        .root_weights(hero)
        .iter()
        .zip(&compatible)
        .map(|(&mine, &other)| f64::from(mine) * f64::from(other))
        .collect();
    let total = weights.iter().sum::<f64>();
    let sigma = solver.average_strategy(root);
    let mut values = Vec::new();
    visit_action_values(game, hero, &solver.average(), &mut |node, evs| {
        if node == root {
            values.extend(
                (0..actions.len()).map(|a| evs[a * combos.len() + slot] / compatible[slot]),
            );
        }
    });
    let probabilities: Vec<_> = sigma
        .chunks_exact(combos.len())
        .map(|row| row[slot])
        .collect();
    let frequencies: Vec<_> = sigma
        .chunks_exact(combos.len())
        .map(|row| {
            row.iter()
                .zip(&weights)
                .map(|(&p, w)| f64::from(p) * w)
                .sum::<f64>()
                / total
        })
        .collect();
    let current_ev = values
        .iter()
        .zip(&probabilities)
        .map(|(&v, &p)| v * p)
        .sum::<f32>();
    let changed = exploitability(
        game,
        &OneAction {
            base: solver.average(),
            root,
            slot,
            combos: combos.len(),
            forced,
        },
    );
    println!(
        "{}",
        json!({
            "hand": hand, "actions": actions, "combo_action_ev_chips": values,
            "combo_action_probabilities": probabilities, "range_action_probabilities": frequencies,
            "combo_range_share": weights[slot] / total, "sweeps": solver.iterations(),
            "forced_action": action, "fixed_opponent_ev_delta": values[forced] - current_ev,
            "before_pct_pot": result.pct_of_pot * 0.5, "after_pct_pot": changed.pct_of_pot * 0.5,
        })
    );
    Ok(())
}
