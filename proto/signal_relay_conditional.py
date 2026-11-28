"""Certify re-solves when a later lock changes in Signal Relay."""

import argparse
from dataclasses import dataclass
from fractions import Fraction
from itertools import product
from statistics import median
from time import perf_counter_ns

from signal_relay import Oracle, Profile, apply_locks, audit, dot, exact_system, make_game
from signal_relay_locks import behaviors, intersect
from signal_switch_online import make_trace
from signal_switch_oracle import ONE, PRIOR_TICKS, ZERO, CertificateError


@dataclass(frozen=True, slots=True)
class Path:
    base: tuple[Fraction, ...]
    numerator_rate: tuple[Fraction, ...]
    denominator_rate: Fraction

    def at(self, distance: Fraction) -> tuple[Fraction, ...]:
        denominator = ONE + distance * self.denominator_rate
        return tuple(
            (value + distance * rate) / denominator
            for value, rate in zip(self.base, self.numerator_rate, strict=True)
        )


def rank_one_path(rows, base, changed_row, changed_column, multiplier):
    if changed_row is None or changed_column is None or not base[changed_column]:
        return Path(base, (ZERO,) * len(base), ZERO)
    direction = exact_system(
        ((row, int(i == changed_row)) for i, row in enumerate(rows)),
        [0] * len(base),
    )
    alpha = multiplier * direction[changed_column]
    beta = multiplier * base[changed_column]
    rates = tuple(alpha * value - beta * step for value, step in zip(base, direction, strict=True))
    return Path(base, rates, alpha)


@dataclass(frozen=True, slots=True)
class SupportedSystem:
    rows: tuple[dict[int, int], ...]
    flow_columns: dict[int, int]
    coupled_rows: dict[int, int]


def supports(system, opposite, payoff, current, other):
    flow = {i: j for j, i in enumerate(current)}
    rows = [{flow[i]: c for i, c in row.items() if i in flow} for row in system.rows]
    coupled = {}
    for j in other:
        column = opposite.columns[j]
        equation = {flow[i]: -c for i, c in payoff[j].items() if i in flow}
        equation.update({len(flow) + index: value for index, value in column.items()})
        coupled[j] = len(rows)
        rows.append(equation)
    return SupportedSystem(tuple(rows), flow, coupled)


def full_path(system: SupportedSystem, flow, prices, changed_row, changed_col, multiplier):
    columns = system.flow_columns
    base = tuple(flow[i] for i in columns) + prices
    compact = rank_one_path(system.rows, base, changed_row, changed_col, multiplier)
    rates = tuple(compact.numerator_rate[columns[i]] if i in columns else ZERO for i in range(len(flow)))
    return Path(flow + prices, rates + compact.numerator_rate[len(columns):], compact.denominator_rate)


@dataclass(frozen=True, slots=True)
class Interval:
    low: Fraction
    high: Fraction
    probability: Fraction
    first: Path
    second: Path
    left_size: int
    right_size: int
    reverse: bool

    def contains(self, value: Fraction):
        distance = value - self.probability
        return (self.low <= value <= self.high
                and ONE + distance * self.first.denominator_rate > ZERO
                and ONE + distance * self.second.denominator_rate > ZERO)

    def profile(self, value: Fraction) -> Profile:
        if not self.contains(value):
            raise ValueError("conditional lock is outside the certified interval")
        delta = value - self.probability
        a, b = self.first.at(delta)[:self.left_size], self.second.at(delta)[:self.right_size]
        return Profile(b, a) if self.reverse else Profile(a, b)


def certify(oracle: Oracle, name: str, value: Fraction, anchor) -> Interval:
    tree = oracle.game.second if oracle.reverse else oracle.game.first
    node = next(decision for decision in tree.decisions if decision.name == name)
    lock_row = oracle.left.conditional_locks[name]
    parent = node.parent
    multiplier = -oracle.left.rows[lock_row][node.actions[1]]
    left_size, right_size = len(anchor.left), len(anchor.right)
    upper_slack = [
        dot(column, anchor.upper) - dot(row, anchor.right)
        for column, row in zip(oracle.left.columns, oracle.by_left, strict=True)
    ]
    lower_slack = [
        dot(row, anchor.left) - dot(column, anchor.lower)
        for column, row in zip(oracle.right.columns, oracle.by_right, strict=True)
    ]
    positive = ([i for i, x in enumerate(anchor.left) if x], [i for i, y in enumerate(anchor.right) if y])
    tight = ([i for i, x in enumerate(upper_slack) if x == 0], [i for i, y in enumerate(lower_slack) if y == 0])

    for left_support, right_support in (positive, tight) if positive != tight else (positive,):
        a = supports(oracle.left, oracle.right, oracle.by_right, left_support, right_support)
        b = supports(oracle.right, oracle.left, oracle.by_left, right_support, left_support)
        affected_row = b.coupled_rows.get(parent)
        try:
            first = full_path(a, anchor.left, anchor.lower, lock_row, a.flow_columns.get(parent), multiplier)
            second = full_path(b, anchor.right, anchor.upper, affected_row, len(right_support) + lock_row, multiplier)
        except CertificateError:
            continue
        low, high = ZERO, ONE
        for path, size in ((first, left_size), (second, right_size)):
            low, high = intersect(low, high, value, ONE, path.denominator_rate)
            for mass, rate in zip(path.base[:size], path.numerator_rate[:size], strict=True):
                low, high = intersect(low, high, value, mass, rate)
        x, u = first.numerator_rate[:left_size], first.numerator_rate[left_size:]
        y, v = second.numerator_rate[:right_size], second.numerator_rate[right_size:]
        for row, column, slack in zip(oracle.by_right, oracle.right.columns, lower_slack, strict=True):
            low, high = intersect(low, high, value, slack, dot(row, x) - dot(column, u))
        for i, (column, row, slack) in enumerate(zip(oracle.left.columns, oracle.by_left, upper_slack, strict=True)):
            rate = dot(column, v) - dot(row, y)
            if i == parent:
                if affected_row is not None:
                    # The sole parameter-dependent upper equality is already exact.
                    continue
                # No upper equality changed. The second path is constant.
                rate += multiplier * anchor.upper[lock_row]
            low, high = intersect(low, high, value, slack, rate)
        if low < high:
            return Interval(low, high, value, first, second, left_size, right_size, oracle.reverse)
    a, b = anchor.left + anchor.lower, anchor.right + anchor.upper
    return Interval(
        value, value, value, Path(a, (ZERO,) * len(a), ZERO), Path(b, (ZERO,) * len(b), ZERO),
        left_size, right_size, oracle.reverse,
    )


class Solver:
    def __init__(self, game, prior, player, name):
        if player not in ("a", "b"):
            raise ValueError("player must be a or b")
        tree = game.first if player == "a" else game.second
        if not any(d.name == name and d.parent is not None for d in tree.decisions):
            raise ValueError("the changing lock must be at a later decision")
        self.game, self.prior, self.player, self.name = game, prior, player, name
        self.cache: list[Interval] = []
        self.solves = self.attempts = 0

    def oracle(self, probability):
        return Oracle(apply_locks(self.game, [(self.player, self.name, probability)]), self.prior,
                      reverse=self.player == "b")

    def interval(self, probability):
        if not isinstance(probability, (int, Fraction)) or not ZERO <= probability <= ONE:
            raise ValueError("lock must be a rational probability in [0, 1]")
        for found in reversed(self.cache):
            if found.contains(probability):
                return found
        oracle = self.oracle(probability)
        solved = oracle.solve()
        self.solves += 1
        self.attempts += oracle.attempts
        interval = certify(oracle, self.name, probability, solved)
        self.cache.append(interval)
        return interval

    def checked(self, probability, interval):
        profile = interval.profile(probability)
        verified = audit(self.game, self.prior, profile, (self.player, self.name, probability))
        if verified.first_gain or verified.second_gain:
            raise CertificateError("conditional lock reuse failed the exact audit")
        return profile, verified


def reached_label(game, prior, player):
    shown = Oracle(game, prior).solve()
    tree, flows, other, opposing = (
        (game.first, shown.left, game.second, shown.right) if player == "a"
        else (game.second, shown.right, game.first, shown.left)
    )
    reached = {node.name.split(".", 2)[2] for node in other.decisions if node.parent is not None and opposing[node.parent]}
    return next(node.name for node in tree.decisions
                if node.parent is not None and flows[node.parent] and node.name.split(".", 2)[2] in reached)


def check():
    profiles, moved, nonlinear = 0, 0, 0
    for types, player, seed in product((1, 2, 4), ("a", "b"), (19, 54, 183)):
        prior = (47 * seed) % (PRIOR_TICKS + 1)
        game = make_game(types, seed, True)
        name = reached_label(game, prior, player)
        solver = Solver(game, prior, player, name)
        for p in (Fraction(1, 2), Fraction(7, 19), Fraction(2, 3), ZERO, ONE):
            interval = solver.interval(p)
            for q in {p, interval.low, interval.high, (interval.low + interval.high) / 2}:
                if not interval.contains(q):
                    continue
                _, actual = solver.checked(q, interval)
                expected = Oracle(apply_locks(game, [(player, name, q)]), prior).solve().verified
                if actual != expected:
                    raise AssertionError("rank-one certificate differs from a fresh solve")
                profiles += 1
                if q != interval.probability:
                    moved += 1
                    nonlinear += bool(interval.first.denominator_rate or interval.second.denominator_rate)
    if not moved or not nonlinear:
        raise AssertionError("tests did not exercise a changing rational denominator")
    print(f"Verified {profiles} profiles, including {moved} nonanchor queries and {nonlinear} with changing denominators.")


def time_direct(solver, probabilities):
    start = perf_counter_ns()
    values = [solver.oracle(p).solve().verified.value for p in probabilities]
    return values, (perf_counter_ns() - start) / 1_000_000


def time_cached(solver, probabilities):
    start = perf_counter_ns()
    values, hits = [], []
    for index, probability in enumerate(probabilities):
        begin = perf_counter_ns()
        before = solver.solves
        interval = solver.interval(probability)
        values.append(solver.checked(probability, interval)[1].value)
        end = perf_counter_ns()
        if index == 0:
            first_ms = (end - start) / 1_000_000
        if before == solver.solves:
            hits.append((end - begin) / 1000)
    return values, first_ms, (perf_counter_ns() - start) / 1_000_000, hits


def benchmark(trials, queries):
    print("types,player,decision,trace,seed,queries,direct_ms,cached_ms,cached_first_ms,cached_solves,"
          "optimizer_attempts,hit_median_us", flush=True)
    for types, player, trace in product((4, 8), ("a", "b"), ("near", "sweep")):
        for trial in range(trials):
            seed, prior = 701 + trial, PRIOR_TICKS // 2
            game = make_game(types, seed, True)
            name = reached_label(game, prior, player)
            solver = Solver(game, prior, player, name)
            probabilities = [Fraction(p, PRIOR_TICKS) for p in make_trace(trace, queries, seed)]
            if trial % 2:
                values, first, cached, hits = time_cached(solver, probabilities)
                expected, direct = time_direct(solver, probabilities)
            else:
                expected, direct = time_direct(solver, probabilities)
                values, first, cached, hits = time_cached(solver, probabilities)
            if expected != values:
                raise AssertionError("conditional-lock values disagree")
            row = (
                types, player, name, trace, seed, queries, direct, cached, first, solver.solves,
                solver.attempts, median(hits) if hits else "",
            )
            print(",".join(f"{x:.6f}" if isinstance(x, float) else str(x) for x in row), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("check", "query", "bench"))
    parser.add_argument("--types", type=int, default=4)
    parser.add_argument("--seed", type=int, default=19)
    parser.add_argument("--prior", type=int, default=2048)
    parser.add_argument("--late-lock", nargs=2, metavar=("PLAYER", "DECISION"))
    parser.add_argument("--lock", nargs=3, action="append", metavar=("PLAYER", "DECISION", "PROB"), default=[])
    parser.add_argument("--prob", action="append", type=Fraction)
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--queries", type=int, default=16)
    args = parser.parse_args()
    if min(args.types, args.trials) < 1 or args.queries < 2:
        parser.error("positive types, trials and at least two queries are required")
    try:
        if args.command == "check":
            check()
        elif args.command == "bench":
            benchmark(args.trials, args.queries)
        else:
            game = apply_locks(make_game(args.types, args.seed), args.lock)
            player, name = args.late_lock or ("a", reached_label(game, args.prior, "a"))
            solver = Solver(game, args.prior, player, name)
            for probability in args.prob or [Fraction(1, 2)]:
                interval = solver.interval(probability)
                profile, result = solver.checked(probability, interval)
                tree, flow = (game.first, profile.first) if player == "a" else (game.second, profile.second)
                observed = dict(behaviors(tree, flow, (name, probability)))[name]
                print(f"Lock {player} {name} at {observed}, certified bounds {interval.low} to {interval.high}")
                print(f"Value {result.value}, exact whole-game exploitability {result.exploitability} points")
            print(f"Optimizer solves {solver.solves}")
    except (ValueError, ZeroDivisionError, CertificateError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
