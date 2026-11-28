use engine::br::visit_action_values;
use engine::cfr::Solver;
use engine::config::NodeLock;
use engine::game::Game;
use engine::nlhe::NlheGame;
use engine::tree::{Action, ActionLabel, NodeKind};
use serde::Serialize;

use crate::spot::{AutoSizing, path_nodes};

#[derive(Serialize)]
pub struct SizingReport {
    pub candidate_tree_nodes: usize,
    pub retained_tree_nodes: usize,
    pub pilot_iterations: u64,
}

fn is_candidate(action: &Action, auto: &AutoSizing) -> bool {
    matches!(action.label, ActionLabel::Bet(_))
        || auto.include_raises && matches!(action.label, ActionLabel::Raise(_))
}

fn lock_masks(game: &NlheGame, locks: &[NodeLock]) -> Result<Vec<u8>, String> {
    let mut required = vec![0; game.num_nodes()];
    for lock in locks {
        let path = path_nodes(game.tree(), &lock.line)?;
        for pair in path.windows(2) {
            if let NodeKind::Decision { actions, .. } = &game.node_at(pair[0]).kind {
                let index = actions
                    .iter()
                    .position(|action| action.child == pair[1])
                    .expect("resolved action");
                required[pair[0] as usize] |= 1 << index;
            }
        }
        let node = *path.last().expect("path includes root");
        let NodeKind::Decision { player, actions } = &game.node_at(node).kind else {
            return Err("a sizing lock must name a decision".into());
        };
        let combos = game.combo_count(node, *player);
        let distribution = lock.expand(actions.len(), combos)?;
        for (index, probabilities) in distribution.chunks(combos.max(1)).enumerate() {
            if probabilities.iter().any(|&p| p > 0.0) {
                required[node as usize] |= 1 << index;
            }
        }
    }
    Ok(required)
}

fn candidate_mask(actions: &[Action], auto: &AutoSizing) -> u8 {
    actions.iter().enumerate().fold(0, |mask, (index, action)| {
        if is_candidate(action, auto) {
            mask | (1 << index)
        } else {
            mask
        }
    })
}

/// Scores each menu by the value of playing its best available action per combo
/// against the pilot profile, with that profile held fixed in the continuation.
fn best_menu(
    candidates: u8,
    mandatory: u8,
    keep: u32,
    values: &[f32],
    combos: &[u32],
    weights: &[f32; 1326],
) -> u8 {
    let mut best = (f64::NEG_INFINITY, u8::MAX);
    let pinned = mandatory & candidates;
    let mut subset = candidates;
    while subset != 0 {
        let mask = subset | mandatory;
        if subset.count_ones() == keep && subset & pinned == pinned {
            let mut score = 0.0;
            for (slot, &combo) in combos.iter().enumerate() {
                let value = values
                    .chunks_exact(combos.len())
                    .enumerate()
                    .filter(|(index, _)| mask & (1 << index) != 0)
                    .map(|(_, action)| action[slot])
                    .fold(f32::NEG_INFINITY, f32::max);
                score += f64::from(value) * f64::from(weights[combo as usize]);
            }
            if score > best.0 || (score == best.0 && mask < best.1) {
                best = (score, mask);
            }
        }
        subset = (subset - 1) & candidates;
    }
    best.1
}

pub fn select(
    solver: Solver<NlheGame>,
    auto: &AutoSizing,
    locks: &[NodeLock],
) -> Result<(engine::tree::GameTree, SizingReport), String> {
    let game = solver.game();
    let required = lock_masks(game, locks)?;
    let k = auto.keep as u32;
    for (index, &mask) in required.iter().enumerate().filter(|(_, mask)| **mask != 0) {
        if let NodeKind::Decision { actions, .. } = &game.node_at(index as u32).kind {
            if (mask & candidate_mask(actions, auto)).count_ones() > k {
                return Err(format!(
                    "the starting nodelocks require more than {k} candidate sizes at node {index}"
                ));
            }
        }
    }

    let mut plan = vec![u8::MAX; game.num_nodes()];
    for player in [0, 1] {
        let mut weights = [0.0; 1326];
        for (&index, &weight) in game
            .combo_indices(game.root(), player)
            .iter()
            .zip(game.root_weights(player))
        {
            weights[index as usize] = weight;
        }
        visit_action_values(game, player, &solver.average(), &mut |node, values| {
            let NodeKind::Decision { actions, .. } = &game.node_at(node).kind else {
                unreachable!("observer visits decisions");
            };
            let candidates = candidate_mask(actions, auto);
            if candidates.count_ones() <= k {
                return;
            }
            let all = ((1u16 << actions.len()) - 1) as u8;
            let mandatory = (all & !candidates) | required[node as usize];
            plan[node as usize] = best_menu(
                candidates,
                mandatory,
                k,
                values,
                game.combo_indices(node, player),
                &weights,
            );
        });
    }
    let candidate_tree_nodes = game.num_nodes();
    let iterations = solver.iterations();
    let tree = solver.into_game().into_tree().retain_actions(&plan);
    let report = SizingReport {
        candidate_tree_nodes,
        retained_tree_nodes: tree.len(),
        pilot_iterations: iterations,
    };
    Ok((tree, report))
}
