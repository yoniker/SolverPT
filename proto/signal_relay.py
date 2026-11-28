"""Exact-audited sequence-form solving for a fictional points game."""

import argparse
from dataclasses import dataclass, replace
from fractions import Fraction
from itertools import product
from math import gcd
from random import Random
from sys import platform, stderr
from time import perf_counter_ns

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import csr_matrix, hstack

from signal_switch_oracle import ONE, PRIOR_TICKS, ZERO, CertificateError, common_denominator, prior_weights


@dataclass(frozen=True, slots=True)
class Decision:
    name: str
    parent: int | None
    actions: tuple[int, int]
    lock: Fraction | None = None


@dataclass(frozen=True, slots=True)
class Tree:
    decisions: tuple[Decision, ...]

    @property
    def size(self):
        return 2 * len(self.decisions)

    def with_locks(self, locks):
        names = {decision.name for decision in self.decisions}
        if any(name not in names or not isinstance(value, (int, Fraction)) or not ZERO <= value <= ONE
               for name, value in locks.items()):
            raise ValueError("invalid decision or probability")
        return Tree(tuple(replace(decision, lock=locks.get(decision.name, decision.lock)) for decision in self.decisions))


@dataclass(frozen=True, slots=True)
class Cell:
    first: int
    second: int
    low: int
    high: int


@dataclass(frozen=True, slots=True)
class Game:
    first: Tree
    second: Tree
    cells: tuple[Cell, ...]
    mass: int


def make_tree(types: int, first: bool, rng: Random, locked: bool):
    decisions = []
    leaves = {}

    def decision(name, parent):
        first_action = 2 * len(decisions)
        lock = Fraction(rng.choice((0, 1, 3, 5, 8)), 8) if locked and rng.randrange(5) == 0 else None
        options = (first_action, first_action + 1)
        decisions.append(Decision(name, parent, options, lock))
        return options

    for signal in range(types):
        routes = decision(f"route.{signal}", None) if first else None
        for route in (0, 1):
            replies = decision(f"response.{signal}.{route}", None) if not first else None
            for reply in (0, 1):
                parent = routes[route] if first else replies[reply]
                leaves[signal, route, reply] = decision(f"label.{signal}.{route}.{reply}", parent)
    return Tree(tuple(decisions)), leaves


def make_game(types: int, seed: int, locked=False, branch_scores=None) -> Game:
    if types < 1:
        raise ValueError("types must be positive")
    rng = Random(seed)
    first, a_leaves = make_tree(types, True, rng, locked)
    second, b_leaves = make_tree(types, False, rng, locked)
    low = [rng.randrange(1, 8) for _ in range(types * types)]
    high = low.copy()
    rng.shuffle(high)
    cells = []
    for i, j in product(range(types), repeat=2):
        count = i * types + j
        for route, reply, a, b in product((0, 1), repeat=4):
            score = rng.randrange(-9, 10) if branch_scores is None else branch_scores[route][reply]
            if score:
                cells.append(Cell(a_leaves[i, route, reply][a], b_leaves[j, route, reply][b],
                                  low[count] * score, high[count] * score))
    return Game(first, second, tuple(cells), sum(low))


@dataclass(frozen=True, slots=True)
class Profile:
    first: tuple[Fraction, ...]
    second: tuple[Fraction, ...]


@dataclass(frozen=True, slots=True)
class Audit:
    value: Fraction
    first_gain: Fraction
    second_gain: Fraction

    @property
    def exploitability(self):
        return (self.first_gain + self.second_gain) / 2


def effective_lock(decision, override):
    return override[1] if override is not None and decision.name == override[0] else decision.lock


def validate(tree: Tree, realization, override=None):
    if len(realization) != tree.size or any(not isinstance(x, (int, Fraction)) or x < ZERO for x in realization):
        raise CertificateError("invalid realization vector")
    for decision in tree.decisions:
        a, b = decision.actions
        reach = ONE if decision.parent is None else realization[decision.parent]
        lock = effective_lock(decision, override)
        if realization[a] + realization[b] != reach or (lock is not None and realization[b] != lock * reach):
            raise CertificateError(f"flow or lock violation at {decision.name}")


def realize(tree, behavior):
    flow = [ZERO] * tree.size
    for decision, second in zip(tree.decisions, behavior, strict=True):
        a, b = decision.actions
        reach = ONE if decision.parent is None else flow[decision.parent]
        flow[a], flow[b] = (ONE - second) * reach, second * reach
    return tuple(flow)


def best_response(tree, scores, maximize, override=None):
    continuation = list(scores)
    total = 0
    choose = max if maximize else min
    for decision in reversed(tree.decisions):
        a, b = decision.actions
        lock = effective_lock(decision, override)
        value = choose(continuation[a], continuation[b]) if lock is None else (
            (ONE - lock) * continuation[a] + lock * continuation[b]
        )
        if decision.parent is None:
            total += value
        else:
            continuation[decision.parent] += value
    return total


def dot(terms, vector):
    return sum(coefficient * vector[index] for index, coefficient in terms.items())


def raw_scores(game, prior, first, second):
    w0, w1 = prior_weights(prior)
    a, b = [0] * game.first.size, [0] * game.second.size
    for cell in game.cells:
        payoff = w0 * cell.low + w1 * cell.high
        a[cell.first] += payoff * second[cell.second]
        b[cell.second] += payoff * first[cell.first]
    return a, b


def audit(game: Game, prior: int, profile: Profile, edit=None) -> Audit:
    first_edit = edit[1:] if edit is not None and edit[0] == "a" else None
    second_edit = edit[1:] if edit is not None and edit[0] == "b" else None
    validate(game.first, profile.first, first_edit)
    validate(game.second, profile.second, second_edit)
    da, a = common_denominator(profile.first)
    db, b = common_denominator(profile.second)
    g_a, g_b = raw_scores(game, prior, a, b)
    scale = game.mass * PRIOR_TICKS
    shown = Fraction(sum(x * g for x, g in zip(a, g_a, strict=True)), scale * da * db)
    upper = Fraction(best_response(game.first, g_a, True, first_edit)) / (scale * db)
    lower = Fraction(best_response(game.second, g_b, False, second_edit)) / (scale * da)
    return Audit(shown, upper - shown, shown - lower)


def matrix(rows, width):
    row_indices, columns, values = [], [], []
    for index, row in enumerate(rows):
        for col, value in row.items():
            if value:
                row_indices.append(index)
                columns.append(col)
                values.append(value)
    return csr_matrix((values, (row_indices, columns)), shape=(len(rows), width), dtype=float)


def normalized_matrix(rows, width):
    scales = tuple(max(abs(value) for value in row.values()) for row in rows)
    return matrix(
        tuple({index: coefficient / scale for index, coefficient in row.items()}
              for row, scale in zip(rows, scales, strict=True)),
        width,
    ), scales


@dataclass(frozen=True, slots=True)
class FlowSystem:
    rows: tuple[dict[int, int], ...]
    columns: tuple[dict[int, int], ...]
    rhs: tuple[Fraction, ...]
    root_locks: dict[str, int]
    conditional_locks: dict[str, int]


def flow_system(tree: Tree):
    rows, rhs, roots, conditional = [], [], {}, {}
    columns = [dict() for _ in range(tree.size)]
    for decision in tree.decisions:
        a, b = decision.actions
        parent = decision.parent
        flow = {a: 1, b: 1}
        if parent is not None:
            flow[parent] = -1
        rows.append(flow)
        rhs.append(ONE if parent is None else ZERO)
        if decision.lock is not None:
            if parent is None:
                roots[decision.name] = len(rows)
                rows.append({b: 1})
                rhs.append(decision.lock)
            else:
                conditional[decision.name] = len(rows)
                rows.append({b: decision.lock.denominator, parent: -decision.lock.numerator})
                rhs.append(ZERO)
    for index, row in enumerate(rows):
        for seq, entry in row.items():
            if entry:
                columns[seq][index] = entry
    return FlowSystem(tuple(rows), tuple(columns), tuple(rhs), roots, conditional)


def exact_system(equations, proposal):
    """Sparse integer elimination with exact back substitution."""
    pending = []
    for coefficients, rhs in equations:
        rhs = Fraction(rhs)
        pending.append(({i: c * rhs.denominator for i, c in coefficients.items() if c}, rhs.numerator))
    pivots = []
    for column in range(len(proposal)):
        choices = [i for i, (row, _) in enumerate(pending) if column in row]
        if not choices:
            continue
        index = min(choices, key=lambda i: (len(pending[i][0]), abs(pending[i][0][column])))
        pivot, target = pending.pop(index)
        pivots.append((column, pivot, target))
        for r, (row, rhs) in enumerate(pending):
            if column not in row:
                continue
            shared = gcd(pivot[column], row[column])
            a, b = pivot[column] // shared, row[column] // shared
            reduced = {key: a * value for key, value in row.items()}
            for key, value in pivot.items():
                reduced[key] = reduced.get(key, 0) - b * value
            reduced = {key: value for key, value in reduced.items() if value}
            right = a * rhs - b * target
            factor = gcd(right, *reduced.values())
            if factor > 1:
                reduced = {key: value // factor for key, value in reduced.items()}
                right //= factor
            pending[r] = (reduced, right)
    if any(rhs for _, rhs in pending):
        raise CertificateError("inconsistent exact support equations")
    result = [Fraction(float(x)).limit_denominator(1_000_000) for x in proposal]
    for column, row, rhs in reversed(pivots):
        result[column] = (Fraction(rhs) - sum(c * result[i] for i, c in row.items() if i != column)) / row[column]
    return tuple(result)


def exact_side(system, rhs, opposite, payoffs, flow, prices, alternative_flow, tolerance, scale):
    support = {i: j for j, i in enumerate(i for i, probability in enumerate(flow) if probability > tolerance)}
    count = len(support)
    equations = [
        ({support[i]: coefficient for i, coefficient in row.items() if i in support}, bound)
        for row, bound in zip(system.rows, rhs, strict=True)
    ]
    for i, (coefficients, column) in enumerate(zip(payoffs, opposite.columns, strict=True)):
        slack = dot(column, prices) - dot(coefficients, flow)
        if alternative_flow[i] > tolerance or abs(slack) <= tolerance * scale:
            equation = {support[j]: -value for j, value in coefficients.items() if j in support}
            equation.update({count + j: value for j, value in column.items()})
            equations.append((equation, 0))
    result = exact_system(equations, [float(flow[i]) for i in support] + list(prices))
    return tuple(result[support[i]] if i in support else ZERO for i in range(len(flow))), result[count:]


@dataclass(frozen=True, slots=True)
class Solution:
    left: tuple[Fraction, ...]
    right: tuple[Fraction, ...]
    upper: tuple[Fraction, ...]
    lower: tuple[Fraction, ...]
    verified: Audit


class Oracle:
    """Sparse sequence-form LP. Acceptance requires an independent exact audit."""

    def __init__(self, game: Game, prior: int, reverse=False):
        self.game = game
        self.prior = prior
        self.reverse = reverse
        self.scale = game.mass * PRIOR_TICKS
        left, right = (game.second, game.first) if reverse else (game.first, game.second)
        self.left, self.right = flow_system(left), flow_system(right)
        self.by_left, self.by_right = [dict() for _ in range(left.size)], [dict() for _ in range(right.size)]
        low, high = prior_weights(prior)
        for cell in game.cells:
            value = low * cell.low + high * cell.high
            if value:
                i, j, coeff = (cell.second, cell.first, -value) if reverse else (cell.first, cell.second, value)
                total = self.by_left[i].get(j, 0) + coeff
                self.by_left[i][j] = self.by_right[j][i] = total
        payoff = matrix(self.by_left, right.size) / self.scale
        left_matrix, self.left_scales = normalized_matrix(self.left.rows, left.size)
        right_matrix, self.right_scales = normalized_matrix(self.right.rows, right.size)
        self.inequalities = hstack([payoff, -left_matrix.T], format="csr")
        self.equalities = hstack([
            right_matrix,
            csr_matrix((len(self.right.rows), len(self.left.rows))),
        ], format="csr")
        self.numeric_right_rhs = [float(value / scale) for value, scale in
                                  zip(self.right.rhs, self.right_scales, strict=True)]
        self.bounds = [(0, None)] * right.size + [(None, None)] * len(self.left.rows)
        self.zeros = np.zeros(left.size)
        self.attempts = 0

    def profile(self, left, right):
        return Profile(right, left) if self.reverse else Profile(left, right)

    def solve(self, lock=None):
        left_rhs = list(self.left.rhs)
        edit = None
        if lock is not None:
            name, probability = lock
            if name not in self.left.root_locks or not isinstance(probability, (int, Fraction)) or not ZERO <= probability <= ONE:
                raise ValueError("the selected root decision needs a probability lock")
            left_rhs[self.left.root_locks[name]] = probability
            edit = ("b" if self.reverse else "a", name, probability)
        right_size = len(self.by_right)
        objective = [0] * right_size + [float(value / scale) for value, scale in
                                      zip(left_rhs, self.left_scales, strict=True)]
        last = None
        for method, tolerance in (("highs-ds", 2e-8), ("highs-ipm", 2e-9)):
            self.attempts += 1
            result = linprog(
                objective, A_ub=self.inequalities, b_ub=self.zeros, A_eq=self.equalities,
                b_eq=self.numeric_right_rhs, bounds=self.bounds, method=method,
                options={"primal_feasibility_tolerance": 1e-9, "dual_feasibility_tolerance": 1e-9},
            )
            try:
                if not result.success:
                    raise CertificateError(result.message)
                left_proposal = -result.ineqlin.marginals
                right_proposal = result.x[:right_size]
                upper_proposal = [float(value) * (self.scale / scale) for value, scale in
                                  zip(result.x[right_size:], self.left_scales, strict=True)]
                lower_proposal = [float(value) * (self.scale / scale) for value, scale in
                                  zip(result.eqlin.marginals, self.right_scales, strict=True)]
                right, upper = exact_side(
                    self.right, self.right.rhs, self.left, self.by_left, right_proposal,
                    upper_proposal, left_proposal, tolerance, self.scale,
                )
                left, lower = exact_side(
                    self.left, left_rhs, self.right, self.by_right, left_proposal,
                    lower_proposal, right_proposal, tolerance, self.scale,
                )
                verified = audit(self.game, self.prior, self.profile(left, right), edit)
                if verified.first_gain or verified.second_gain:
                    raise CertificateError("nonzero exact full-game gain")
                if any(dot(column, upper) < dot(row, right)
                       for column, row in zip(self.left.columns, self.by_left, strict=True)):
                    raise CertificateError("infeasible upper-bound prices")
                if any(dot(column, lower) > dot(row, left)
                       for column, row in zip(self.right.columns, self.by_right, strict=True)):
                    raise CertificateError("infeasible lower-bound prices")
                value = (-verified.value if self.reverse else verified.value) * self.scale
                if sum(a * b for a, b in zip(left_rhs, upper, strict=True)) != value or sum(
                    a * b for a, b in zip(self.right.rhs, lower, strict=True)
                ) != value:
                    raise CertificateError("exact dual bounds disagree with full-game value")
                return Solution(left, right, upper, lower, verified)
            except CertificateError as error:
                last = error
        raise CertificateError(f"could not certify solution: {last}") from last


def check_pure_plans(game, prior, shown):
    lo, hi = prior_weights(prior)

    def payoff(x, y):
        raw = sum((lo * cell.low + hi * cell.high) * x[cell.first] * y[cell.second] for cell in game.cells)
        return Fraction(raw) / (game.mass * PRIOR_TICKS)

    def plans(tree):
        allowed = [(ZERO, ONE) if d.lock is None else (d.lock,) for d in tree.decisions]
        for behavior in product(*allowed):
            yield realize(tree, behavior)

    value = payoff(shown.first, shown.second)
    upper = max(payoff(x, shown.second) for x in plans(game.first))
    lower = min(payoff(shown.first, y) for y in plans(game.second))
    if audit(game, prior, shown) != Audit(value, upper - value, value - lower):
        raise AssertionError("independent pure-plan enumeration disagrees")


def check():
    game = make_game(1, 53, branch_scores=((0, -2), (2, 0)))
    shown = Profile(realize(game.first, [ZERO] * len(game.first.decisions)),
                    realize(game.second, [ZERO] * len(game.second.decisions)))
    full = audit(game, 2048, shown)
    if (full.first_gain, full.second_gain) != (2, 2):
        raise AssertionError("early-decision counterexample failed")
    fixed = replace(game, first=game.first.with_locks({"route.0": ZERO}),
                    second=game.second.with_locks({"response.0.0": ZERO, "response.0.1": ZERO}))
    if audit(fixed, 2048, shown).exploitability:
        raise AssertionError("the conditional game should pass after fixing the early actions")
    check_pure_plans(game, 2048, shown)
    for seed in range(5):
        game = make_game(1, seed, True)
        rng = Random(seed)
        realizations = []
        for tree in (game.first, game.second):
            choices = [
                node.lock if node.lock is not None else Fraction(rng.randrange(8), 7)
                for node in tree.decisions
            ]
            realizations.append(realize(tree, choices))
        shown = Profile(*realizations)
        check_pure_plans(game, rng.randrange(PRIOR_TICKS + 1), shown)
    count, attempts = 0, 0
    for types, seed, locks in product((1, 2, 4, 8), (19, 54, 725), (False, True)):
        game = make_game(types, seed, locks)
        for prior in (0, 1, 1576, 2048, 4095, 4096):
            oracle = Oracle(game, prior)
            oracle.solve()
            count += 1
            attempts += oracle.attempts
    print("Fixing both early choices hides a two-point deviation for each player.")
    print("Independent pure-plan enumeration agreed on six displayed strategies.")
    print(f"Verified {count} whole-game equilibria in {attempts} optimizer attempts.")


def apply_locks(game, edits):
    a, b = {}, {}
    for player, key, probability in edits:
        if player not in ("a", "b"):
            raise ValueError("a lock needs player a or b")
        (a if player == "a" else b)[key] = Fraction(probability)
    return replace(game, first=game.first.with_locks(a), second=game.second.with_locks(b))


def scale_benchmark(sizes, trials, seed, prior, locked):
    from resource import RUSAGE_SELF, getrusage

    print("types,seed,locked,stored_cells,first_sequences,second_sequences,build_ms,"
          "solve_and_audit_ms,standalone_audit_ms,peak_rss_kib,certified", flush=True)
    for size in sizes:
        for i in range(trials):
            game = make_game(size, seed + i, locked)
            start = perf_counter_ns()
            oracle = Oracle(game, prior)
            ready = perf_counter_ns()
            audit_ms = ""
            certified = 0
            try:
                result = oracle.solve()
                solved = perf_counter_ns()
                checked = audit(game, prior, oracle.profile(result.left, result.right))
                audit_ms = (perf_counter_ns() - solved) / 1_000_000
                if checked != result.verified:
                    raise AssertionError("scaling audit disagrees with the solved profile")
                certified = 1
            except CertificateError as error:
                solved = perf_counter_ns()
                print(f"{size} types at seed {seed + i}: {error}", file=stderr)
            rss = getrusage(RUSAGE_SELF).ru_maxrss // (1024 if platform == "darwin" else 1)
            row = (
                size, seed + i, int(locked), len(game.cells), game.first.size, game.second.size,
                (ready - start) / 1_000_000, (solved - ready) / 1_000_000, audit_ms, rss, certified,
            )
            print(",".join(f"{x:.6f}" if isinstance(x, float) else str(x) for x in row), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("check", "solve", "scale"))
    parser.add_argument("--types", default=4, type=int)
    parser.add_argument("--seed", default=19, type=int)
    parser.add_argument("--prior", default=2048, type=int)
    parser.add_argument("--locked", action="store_true")
    parser.add_argument("--lock", nargs=3, action="append", metavar=("PLAYER", "DECISION", "PROB"), default=[])
    parser.add_argument("--sizes", type=int, nargs="+", default=[8, 16, 32, 64])
    parser.add_argument("--trials", type=int, default=2)
    args = parser.parse_args()
    try:
        if args.command == "check":
            check()
        elif args.command == "scale":
            if min(args.trials, *args.sizes) < 1:
                parser.error("positive sizes and trials are required")
            scale_benchmark(args.sizes, args.trials, args.seed, args.prior, args.locked)
        else:
            game = apply_locks(make_game(args.types, args.seed, args.locked), args.lock)
            result = Oracle(game, args.prior).solve()
            print(f"First-player value {result.verified.value} fictional points")
            print(f"Exact mean exploitability {result.verified.exploitability} fictional points")
    except (ValueError, ZeroDivisionError, CertificateError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
