//! Exact chip payoff operators for chance-only all-in continuations.
use super::{hand_mask, BoardData, NlheGame, NodeInfo, NodeKind, TreeTerminal, NONE};
use crate::range::NUM_COMBOS;

#[derive(Debug)]
pub(super) struct RunoutPayoff {
    /// Per compatible matchup, wins minus losses across legal runouts.
    /// Rows are contiguous for the acting side on either traversal.
    counts: [Vec<i16>; 2],
    runouts_per_pair: f64,
}

impl RunoutPayoff {
    fn bytes(&self) -> usize {
        self.counts.iter().map(|v| v.len() * size_of::<i16>()).sum()
    }

    pub(super) fn add_value(&self, hero: usize, opp_reach: &[f32], out: &mut [f32], half_net: f64) {
        if opp_reach.is_empty() {
            return;
        }
        let scale = half_net / self.runouts_per_pair;
        for (value, row) in out
            .iter_mut()
            .zip(self.counts[hero].chunks_exact(opp_reach.len()))
        {
            let delta = row
                .iter()
                .zip(opp_reach)
                .map(|(&n, &w)| f64::from(n) * f64::from(w))
                .sum::<f64>();
            *value += (delta * scale) as f32;
        }
    }

    fn build(game: &NlheGame, node: u32) -> Self {
        let deal = &game.chance[game.node_aux[node as usize] as usize];
        let board = &game.boards[deal.board as usize];
        let [left, right] = &board.hands;
        let mut matchup = vec![false; left.len() * right.len()];
        for (i, &hand) in left.iter().enumerate() {
            let mask = hand_mask(hand);
            for (j, &opp) in right.iter().enumerate() {
                matchup[i * right.len() + j] = mask & hand_mask(opp) == 0;
            }
        }

        let mut left_counts = vec![0i16; matchup.len()];
        let mut dense = [vec![0u32; left.len()], vec![0u32; right.len()]];
        let mut slot = [[0; NUM_COMBOS]; 2];
        for (map, indices) in slot.iter_mut().zip(&board.indices) {
            for (row, &combo) in indices.iter().enumerate() {
                map[combo as usize] = row;
            }
        }
        let mut record = |river_board: &BoardData| {
            for side in 0..2 {
                dense[side].fill(0);
                let ranks = river_board.ranks[side].as_ref().expect("river ranks");
                for (child, rank) in ranks.ranked_slots() {
                    let combo = river_board.indices[side][child] as usize;
                    dense[side][slot[side][combo]] = rank + 1;
                }
            }
            let width = right.len();
            for (i, &l) in dense[0].iter().enumerate() {
                if l == 0 {
                    continue;
                }
                let start = i * width;
                let row = &mut left_counts[start..start + width];
                for ((n, &r), &legal) in row
                    .iter_mut()
                    .zip(&dense[1])
                    .zip(&matchup[start..start + width])
                {
                    *n += i16::from((l > r) & (r != 0) & legal)
                        - i16::from((l < r) & (r != 0) & legal);
                }
            }
        };

        if board.board.len() == 3 {
            for &(turn, child) in &deal.outcomes {
                let river_deal = &game.chance[game.node_aux[child as usize] as usize];
                for &(river, showdown) in &river_deal.outcomes {
                    if turn < river {
                        record(&game.boards[game.node_board[showdown as usize] as usize]);
                    }
                }
            }
        } else {
            for &(_, showdown) in &deal.outcomes {
                record(&game.boards[game.node_board[showdown as usize] as usize]);
            }
        }
        let mut right_counts = vec![0; matchup.len()];
        for i in 0..left.len() {
            for j in 0..right.len() {
                right_counts[j * left.len() + i] = -left_counts[i * right.len() + j];
            }
        }

        Self {
            counts: [left_counts, right_counts],
            // A fixed compatible pair blocks four private cards. After a flop
            // the order of the two remaining cards has no payoff effect.
            runouts_per_pair: if board.board.len() == 3 { 990.0 } else { 44.0 },
        }
    }
}

impl NlheGame {
    /// Opt-in research kernel. Reuse showdown payoffs in chance-only branches
    /// with shared boards, while retaining physical card paths in the public
    /// tree. The budget caps persistent matrices. Games with nonlinear payout
    /// maps keep the explicit chance walk. Returns resident matrix bytes.
    pub fn cache_allin_runouts(&mut self, byte_budget: usize) -> usize {
        if !self.runouts.is_empty() || byte_budget == 0 || self.icm.is_some() {
            return self.runouts.iter().map(RunoutPayoff::bytes).sum();
        }
        let mut boards = vec![NONE; self.boards.len()];
        let mut cached_nodes = Vec::new();
        let mut used = 0;
        for (idx, info) in self.info.iter().enumerate() {
            if !matches!(info, NodeInfo::Chance { .. }) {
                continue;
            }
            let deal = &self.chance[self.node_aux[idx] as usize];
            let (_, first_child) = deal.outcomes[0];
            if !matches!(
                self.tree.node(first_child).kind,
                NodeKind::Chance { .. } | NodeKind::Terminal(TreeTerminal::Showdown { .. })
            ) {
                continue;
            }
            // A chance edge in a live betting continuation opens a decision.
            // After an all-in the pot and stakes are identical on every runout.
            let cache = &mut boards[deal.board as usize];
            if *cache == NONE {
                let [left, right] = &self.boards[deal.board as usize].hands;
                let bytes = 2 * size_of::<i16>() * left.len() * right.len();
                if bytes == 0 || bytes > byte_budget - used {
                    continue;
                }
                *cache = self.runouts.len() as u32;
                self.runouts.push(RunoutPayoff::build(self, idx as u32));
                used += bytes;
            }
            cached_nodes.push((idx, *cache));
        }
        for (idx, cache) in cached_nodes {
            let node = self.tree.node(idx as u32);
            let mut term = Self::term_data(
                &self.cfg,
                None,
                node,
                &TreeTerminal::Showdown { pot: node.pot },
                self.node_board[idx],
            );
            term.runout = cache;
            self.info[idx] = NodeInfo::Terminal;
            self.node_aux[idx] = self.terms.len() as u32;
            self.terms.push(term);
        }
        used
    }
}

#[cfg(test)]
mod tests {
    use crate::br::{subtree_values, UniformProfile};
    use crate::config::{Rake, Sizings, SolveConfig};
    use crate::game::Game;

    use super::NlheGame;

    #[test]
    fn cached_payoffs_match_flop_and_turn_walks_for_both_seats_with_rake() {
        let mut config = SolveConfig {
            board: "Qs Jh 2h".into(),
            oop_range: "AhAs,KhKc,7c7d".into(),
            ip_range: "AcAd,JcJd,7c7s".into(),
            rake: Rake {
                percent: 5.0,
                cap: 3.0,
            },
            ..SolveConfig::default()
        };
        config.sizings.oop.flop.bet = Sizings::new(&[], true);
        let mut game = NlheGame::new(&config).unwrap();
        let mut comparisons = Vec::new();
        for line in ["allin,call", "allin,call,9c"] {
            let node = game.tree().resolve_line(line).unwrap();
            for hero in 0..2 {
                let reach: Vec<_> = (0..game.combo_count(node, 1 - hero))
                    .map(|i| (i + 1) as f32 * 0.37)
                    .collect();
                let mut expected = vec![0.0; game.combo_count(node, hero)];
                subtree_values(
                    &game,
                    node,
                    hero,
                    &UniformProfile(&game),
                    &reach,
                    true,
                    &mut expected,
                );
                comparisons.push((node, hero, reach, expected));
            }
        }
        assert_eq!(game.cache_allin_runouts(1), 0);
        assert!(game.cache_allin_runouts(1024 * 1024) > 0);
        for (node, hero, reach, expected) in comparisons {
            let mut actual = vec![0.0; expected.len()];
            subtree_values(
                &game,
                node,
                hero,
                &UniformProfile(&game),
                &reach,
                true,
                &mut actual,
            );
            // The reference sums each chance edge in f32, while the cache
            // accumulates integer runout counts before applying the reaches.
            let payoff_scale = config.starting_pot * 0.5 + config.effective_stack;
            let tolerance = 1e-6 * payoff_scale * reach.iter().copied().map(f64::from).sum::<f64>();
            assert!(
                actual
                    .iter()
                    .zip(&expected)
                    .all(|(&a, &b)| f64::from((a - b).abs()) < tolerance),
                "node {node}, seat {hero}: {actual:?} vs {expected:?}"
            );
        }
    }
}
