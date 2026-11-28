//! Exact suit orbits used only by the training walk. The physical tree remains
//! the source for inspection, locks, and full best-response audits.
use std::collections::HashMap;

use super::{NlheGame, NodeInfo, NodeKind, NONE, NO_CHILD};
use crate::cards::{self, Card};
use crate::game::Game;
use crate::range::combo_index;
use crate::terminal::Hand;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub(crate) struct Permutation([u8; 4]);

const IDENTITY: Permutation = Permutation([0, 1, 2, 3]);

impl Permutation {
    fn card(self, card: Card) -> Card {
        cards::make_card(cards::rank(card), self.0[cards::suit(card) as usize])
    }

    fn followed_by(self, other: Self) -> Self {
        Self(self.0.map(|suit| other.0[suit as usize]))
    }

    fn inverse(self) -> Self {
        let mut suits = [0; 4];
        for (i, suit) in self.0.into_iter().enumerate() {
            suits[suit as usize] = i as u8;
        }
        Self(suits)
    }

    fn fixes_public_cards(self, board: &[Card]) -> bool {
        let flop = &board[..3];
        let mapped = flop
            .iter()
            .fold(0, |mask, &c| mask | cards::card_mask(self.card(c)));
        mapped == cards::mask_of(flop) && board[3..].iter().all(|&c| self.card(c) == c)
    }

    fn combo_slot(self, (a, b): Hand, indices: &[u32]) -> Option<usize> {
        let index = combo_index(self.card(a), self.card(b)) as u32;
        indices.binary_search(&index).ok()
    }
}

/// The subgroup that preserves the entire input game, including every lock.
/// A late asymmetric lock can change reaches at earlier decisions.
pub(crate) fn automorphisms(game: &NlheGame) -> Vec<Permutation> {
    let mut group = vec![IDENTITY];
    if game.tree().board().len() == 5 {
        return group;
    }
    for a in 0..4 {
        for b in (0..4).filter(|&b| b != a) {
            for c in (0..4).filter(|&c| c != a && c != b) {
                let permutation = Permutation([a, b, c, 6 - a - b - c]);
                if permutation != IDENTITY && valid(game, permutation) {
                    group.push(permutation);
                }
            }
        }
    }
    group
}

fn valid(game: &NlheGame, p: Permutation) -> bool {
    let root = game.root();
    if !p.fixes_public_cards(game.tree().board()) {
        return false;
    }
    for player in 0..2 {
        let weights = game.root_weights(player);
        let indices = game.combo_indices(root, player);
        for (&hand, &weight) in game.live_combos(root, player).iter().zip(weights) {
            if p.combo_slot(hand, indices)
                .is_none_or(|j| weights[j] != weight)
            {
                return false;
            }
        }
    }

    // A supplied tree may have a different retained sizing menu at each board.
    // Match all labeled edges rather than assuming its tree is suit-independent.
    let mut stack = vec![(root, root)];
    while let Some((a, b)) = stack.pop() {
        if game.node(a) != game.node(b) {
            return false;
        }
        let (left, right) = (game.node_at(a), game.node_at(b));
        if left.pot != right.pot || left.stacks != right.stacks {
            return false;
        }
        match (&left.kind, &right.kind) {
            (NodeKind::Decision { player, actions }, NodeKind::Decision { actions: other, .. }) => {
                if !locks_match(game, a, b, *player, actions.len(), p) {
                    return false;
                }
                for (l, r) in actions.iter().zip(other) {
                    if l.label != r.label {
                        return false;
                    }
                    stack.push((l.child, r.child));
                }
            }
            (
                NodeKind::Chance { child_for_card, .. },
                NodeKind::Chance {
                    child_for_card: other,
                    ..
                },
            ) => {
                for (card, &l) in child_for_card.iter().enumerate() {
                    let r = other[p.card(card as Card) as usize];
                    match (l, r) {
                        (NO_CHILD, NO_CHILD) => {}
                        (NO_CHILD, _) | (_, NO_CHILD) => return false,
                        _ => stack.push((l, r)),
                    }
                }
            }
            (NodeKind::Terminal(l), NodeKind::Terminal(r)) if l == r => {}
            _ => return false,
        }
    }
    true
}

fn locks_match(game: &NlheGame, a: u32, b: u32, player: u8, count: usize, p: Permutation) -> bool {
    match (game.locked_strategy(a), game.locked_strategy(b)) {
        (None, None) => true,
        (Some(left), Some(right)) => {
            let from = game.live_combos(a, player);
            let to = game.combo_indices(b, player);
            from.len() == to.len()
                && from.iter().enumerate().all(|(i, &hand)| {
                    p.combo_slot(hand, to).is_some_and(|j| {
                        (0..count).all(|action| {
                            left[action * from.len() + i] == right[action * to.len() + j]
                        })
                    })
                })
        }
        _ => false,
    }
}

#[derive(Clone, Copy)]
struct Alias {
    representative: u32,
    map: u32,
}

struct Remapping {
    permutation: Permutation,
    slots: [Vec<u16>; 2],
}

pub(crate) struct Expansion {
    /// Position in the representative results, ordered separately from deals.
    pub(crate) slot: usize,
    /// The representative's local combo slots in this physical parent's order.
    pub(crate) parent_slots: Option<[Vec<u32>; 2]>,
    to_representative: Permutation,
}

pub(crate) struct ChanceGroup {
    pub(crate) outcomes: Vec<usize>,
    pub(crate) expand: Vec<Expansion>,
}

impl ChanceGroup {
    pub(crate) fn parent_slots<'a, G: Game>(
        &'a self,
        game: &'a G,
        node: u32,
        hero: u8,
        physical_outcome: usize,
    ) -> &'a [u32] {
        let player = hero as usize;
        self.expand[physical_outcome]
            .parent_slots
            .as_ref()
            .map_or_else(
                || game.chance_outcome(node, physical_outcome).parent_of_child[player],
                |slots| slots[player].as_slice(),
            )
    }
}

pub(crate) struct SuitPlan {
    pub(crate) group: Vec<Permutation>,
    aliases: Vec<Alias>,
    maps: Vec<Remapping>,
    chance_at: Vec<Option<u8>>,
    chances: Vec<ChanceGroup>,
    projection_at: Vec<Option<u8>>,
    projections: Vec<[Vec<u16>; 2]>,
}

impl SuitPlan {
    pub(crate) fn build(game: &NlheGame, group: Vec<Permutation>) -> Option<Self> {
        if group.len() == 1 {
            return None;
        }
        let n = game.num_nodes();
        let mut builder = Builder {
            game,
            plan: Self {
                group,
                aliases: vec![
                    Alias {
                        representative: NONE,
                        map: NONE
                    };
                    n
                ],
                maps: Vec::new(),
                chance_at: vec![None; n],
                chances: Vec::new(),
                projection_at: vec![None; n],
                projections: Vec::new(),
            },
            maps: HashMap::new(),
            board_chance: vec![None; game.boards.len()],
            board_projection: vec![None; game.boards.len()],
        };
        builder.visit(game.root());
        // A public symmetry can fix all available deals or permute only
        // private cards. In either case there is no chance work to save.
        (!builder.plan.chances.is_empty()).then_some(builder.plan)
    }

    pub(crate) fn is_alias(&self, node: u32) -> bool {
        self.aliases[node as usize].representative != NONE
    }

    pub(crate) fn alias(&self, node: u32, player: u8) -> Option<(u32, &[u16])> {
        let alias = self.aliases[node as usize];
        (alias.representative != NONE).then(|| {
            (
                alias.representative,
                self.maps[alias.map as usize].slots[player as usize].as_slice(),
            )
        })
    }

    pub(crate) fn chance(&self, node: u32) -> Option<&ChanceGroup> {
        self.chance_at[node as usize].map(|i| &self.chances[i as usize])
    }

    pub(crate) fn project(&self, node: u32, player: u8, strategy: &mut [f32]) {
        if let Some(index) = self.projection_at[node as usize] {
            let slots = &self.projections[index as usize][player as usize];
            if slots.is_empty() {
                return;
            }
            for row in strategy.chunks_exact_mut(slots.len()) {
                // Every donor is the smallest index in its orbit and is never
                // overwritten by another orbit. This enforces symmetric reaches
                // before the deals even when floating-point regrets drift.
                for (i, &slot) in slots.iter().enumerate() {
                    row[i] = row[slot as usize];
                }
            }
        }
    }

    pub(crate) fn bytes(&self) -> usize {
        let slots = |map: &[Vec<u16>; 2]| {
            map.iter()
                .map(|slots| slots.capacity() * size_of::<u16>())
                .sum::<usize>()
        };
        self.aliases.capacity() * size_of::<Alias>()
            + (self.chance_at.capacity() + self.projection_at.capacity()) * size_of::<Option<u8>>()
            + self
                .maps
                .iter()
                .map(|m| size_of::<Remapping>() + slots(&m.slots))
                .sum::<usize>()
            + self
                .projections
                .iter()
                .map(|m| size_of::<[Vec<u16>; 2]>() + slots(m))
                .sum::<usize>()
            + self
                .chances
                .iter()
                .map(|g| {
                    size_of::<ChanceGroup>()
                        + g.outcomes.capacity() * size_of::<usize>()
                        + g.expand.capacity() * size_of::<Expansion>()
                        + g.expand
                            .iter()
                            .filter_map(|e| e.parent_slots.as_ref())
                            .flat_map(|m| m.iter())
                            .map(|v| v.capacity() * size_of::<u32>())
                            .sum::<usize>()
                })
                .sum::<usize>()
    }
}

struct Builder<'a> {
    game: &'a NlheGame,
    plan: SuitPlan,
    maps: HashMap<(u32, Permutation), u32>,
    board_chance: Vec<Option<Option<u8>>>,
    board_projection: Vec<Option<Option<u8>>>,
}

impl Builder<'_> {
    fn stabilizer(&self, node: u32) -> Vec<Permutation> {
        self.plan
            .group
            .iter()
            .copied()
            .filter(|p| p.fixes_public_cards(self.game.board_at(node)))
            .collect()
    }

    fn visit(&mut self, node: u32) {
        let game = self.game;
        match game.node(node) {
            NodeInfo::Decision { num_actions, .. } => {
                let board = game.node_board[node as usize] as usize;
                if game.boards[board].board.len() < 5 {
                    self.plan.projection_at[node as usize] = self.projection(board, node);
                }
                for action in 0..num_actions {
                    self.visit(game.child(node, action));
                }
            }
            NodeInfo::Chance { num_outcomes } => {
                let board = game.node_board[node as usize] as usize;
                let group = match self.board_chance[board] {
                    Some(index) => index,
                    None => {
                        let index = self.chance_group(node);
                        self.board_chance[board] = Some(index);
                        index
                    }
                };
                self.plan.chance_at[node as usize] = group;
                if let Some(index) = group {
                    let index = index as usize;
                    for i in 0..self.plan.chances[index].outcomes.len() {
                        let outcome = self.plan.chances[index].outcomes[i];
                        self.visit(game.chance_outcome(node, outcome).child);
                    }
                    // The representative's own river aliases are already known.
                    for k in 0..num_outcomes {
                        let g = &self.plan.chances[index];
                        let representative = g.outcomes[g.expand[k].slot];
                        let p = g.expand[k].to_representative;
                        if representative != k {
                            self.record_aliases(
                                game.chance_outcome(node, k).child,
                                game.chance_outcome(node, representative).child,
                                p,
                            );
                        }
                    }
                } else {
                    for k in 0..num_outcomes {
                        self.visit(game.chance_outcome(node, k).child);
                    }
                }
            }
            NodeInfo::Terminal => {}
        }
    }

    fn projection(&mut self, board: usize, node: u32) -> Option<u8> {
        if let Some(index) = self.board_projection[board] {
            return index;
        }
        let group = self.stabilizer(node);
        let result = (group.len() > 1).then(|| {
            let slots = std::array::from_fn(|p| {
                let indices = self.game.combo_indices(node, p as u8);
                self.game
                    .live_combos(node, p as u8)
                    .iter()
                    .map(|&hand| {
                        group
                            .iter()
                            .map(|perm| perm.combo_slot(hand, indices).unwrap())
                            .min()
                            .unwrap() as u16
                    })
                    .collect()
            });
            let index = self.plan.projections.len() as u8;
            self.plan.projections.push(slots);
            index
        });
        self.board_projection[board] = Some(result);
        result
    }

    fn chance_group(&mut self, node: u32) -> Option<u8> {
        let game = self.game;
        let group = self.stabilizer(node);
        if group.len() < 2 {
            return None;
        }
        let chance = &game.chance[game.node_aux[node as usize] as usize];
        let mut outcomes = Vec::new();
        let mut expand = Vec::new();
        for (k, &(card, _)) in chance.outcomes.iter().enumerate() {
            let (representative, p) = group
                .iter()
                .copied()
                .map(|p| (p.card(card), p))
                .min_by_key(|&(card, _)| card)
                .unwrap();
            let (slot, parent_slots) = if representative == card {
                let slot = outcomes.len();
                outcomes.push(k);
                (slot, None)
            } else {
                // Representatives are first in the ascending physical deal order.
                let slot = outcomes
                    .iter()
                    .position(|&i| chance.outcomes[i].0 == representative)
                    .unwrap();
                let child = chance.outcomes[outcomes[slot]].1;
                let inverse = p.inverse();
                let parent_slots = std::array::from_fn(|p| {
                    let parent = game.combo_indices(node, p as u8);
                    game.live_combos(child, p as u8)
                        .iter()
                        .map(|&hand| inverse.combo_slot(hand, parent).unwrap() as u32)
                        .collect()
                });
                (slot, Some(parent_slots))
            };
            expand.push(Expansion {
                slot,
                parent_slots,
                to_representative: p,
            });
        }
        if outcomes.len() == expand.len() {
            return None;
        }
        let index = self.plan.chances.len() as u8;
        self.plan.chances.push(ChanceGroup { outcomes, expand });
        Some(index)
    }

    fn record_aliases(&mut self, alias: u32, target: u32, p: Permutation) {
        let game = self.game;
        match game.node(alias) {
            NodeInfo::Decision { num_actions, .. } => {
                let other = self.plan.aliases[target as usize];
                let (representative, permutation) = if other.representative == NONE {
                    (target, p)
                } else {
                    (
                        other.representative,
                        p.followed_by(self.plan.maps[other.map as usize].permutation),
                    )
                };
                let board = game.node_board[alias as usize];
                let map = *self.maps.entry((board, permutation)).or_insert_with(|| {
                    let map = self.plan.maps.len() as u32;
                    let slots = std::array::from_fn(|player| {
                        let player = player as u8;
                        let indices = game.combo_indices(representative, player);
                        game.live_combos(alias, player)
                            .iter()
                            .map(|&hand| permutation.combo_slot(hand, indices).unwrap() as u16)
                            .collect()
                    });
                    self.plan.maps.push(Remapping { permutation, slots });
                    map
                });
                self.plan.aliases[alias as usize] = Alias {
                    representative,
                    map,
                };
                for action in 0..num_actions {
                    self.record_aliases(game.child(alias, action), game.child(target, action), p);
                }
            }
            NodeInfo::Chance { .. } => {
                let NodeKind::Chance { child_for_card, .. } = &game.node_at(alias).kind else {
                    unreachable!();
                };
                let NodeKind::Chance {
                    child_for_card: target,
                    ..
                } = &game.node_at(target).kind
                else {
                    unreachable!();
                };
                for (card, &child) in child_for_card.iter().enumerate() {
                    if child != NO_CHILD {
                        self.record_aliases(child, target[p.card(card as Card) as usize], p);
                    }
                }
            }
            NodeInfo::Terminal => {}
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::cfr::{DcfrParams, Solver, StorageMode};
    use crate::config::{NodeLock, Sizings, SolveConfig};

    fn setup() -> SolveConfig {
        let mut config = SolveConfig {
            board: "Qs Jh 2h".into(),
            oop_range: "AcKc,AdKd,AhKh,AsKs,AA".into(),
            ip_range: "KK,QQ,JJ,KQs".into(),
            ..SolveConfig::default()
        };
        for player in [&mut config.sizings.oop, &mut config.sizings.ip] {
            for street in [&mut player.flop, &mut player.turn, &mut player.river] {
                street.bet = Sizings::new(&[66.0], true);
            }
        }
        config
    }

    fn turn(game: &NlheGame, card: &str) -> u32 {
        game.tree()
            .resolve_line(&format!("check,check,{card}"))
            .unwrap()
    }

    fn slot(game: &NlheGame, node: u32, combo: &str) -> usize {
        let cards = cards::parse_cards(combo).unwrap();
        game.combo_indices(node, 0)
            .binary_search(&(combo_index(cards[0], cards[1]) as u32))
            .unwrap()
    }

    #[test]
    fn equivalent_deals_share_policy_but_keep_a_physical_audit() {
        let cfg = setup();
        let params = DcfrParams::default();
        let mut full = Solver::new(NlheGame::new(&cfg).unwrap());
        let mut reuse = Solver::new_with_suit_reuse(NlheGame::new(&cfg).unwrap(), StorageMode::F32);
        assert_eq!(reuse.training_suit_permutations(), 2);
        assert_eq!(reuse.game().num_nodes(), full.game().num_nodes());
        assert!(reuse.storage_entries() < full.storage_entries());
        full.run(1, &params, 0, |_, _, _| {});
        reuse.run(1, &params, 0, |_, _, _| {});
        for (a, b) in full
            .exploitability()
            .br
            .into_iter()
            .zip(reuse.exploitability().br)
        {
            assert!((a - b).abs() < 1e-3, "{a} versus {b}");
        }
        let game = reuse.game();
        let (club, diamond) = (turn(game, "9c"), turn(game, "9d"));
        let (w, v) = (
            reuse.average_strategy(club),
            reuse.average_strategy(diamond),
        );
        let combos = game.combo_count(club, 0);
        for (a, b) in w.chunks_exact(combos).zip(v.chunks_exact(combos)) {
            assert_eq!(a[slot(game, club, "AcKc")], b[slot(game, diamond, "AdKd")]);
        }
    }

    #[test]
    fn an_independent_lock_splits_the_plan_and_a_symmetric_pair_restores_it() {
        let cfg = setup();
        let mut solver =
            Solver::new_with_suit_reuse(NlheGame::new(&cfg).unwrap(), StorageMode::I16);
        let compact = solver.storage_entries();
        let mut lock = NodeLock {
            line: "check,check,9c".into(),
            player: 0,
            freqs: Some(vec![1.0, 0.0, 0.0]),
            strategy: None,
        };
        solver.run(1, &DcfrParams::default(), 0, |_, _, _| {});
        solver.replace_locks(&[lock.clone()]).unwrap();
        assert_eq!(solver.training_suit_permutations(), 1);
        assert_eq!(solver.iterations(), 0);
        assert!(solver.storage_entries() > compact);
        assert!(solver
            .game()
            .locked_strategy(turn(solver.game(), "9d"))
            .is_none());
        let first = lock.clone();
        lock.line = "check,check,9d".into();
        solver.replace_locks(&[first, lock]).unwrap();
        assert_eq!(solver.training_suit_permutations(), 2);
        assert_eq!(solver.storage_entries(), compact);
    }
}
