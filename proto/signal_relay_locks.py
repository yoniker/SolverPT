"""Reuse exact whole-game strategies when one early lock changes."""

import argparse
from dataclasses import dataclass
from fractions import Fraction
from itertools import product
from statistics import median
from time import perf_counter_ns

from signal_relay import Oracle, Solution, apply_locks, audit, dot, effective_lock, exact_system, make_game
from signal_switch_online import make_trace
from signal_switch_oracle import ONE, PRIOR_TICKS, ZERO, CertificateError


@dataclass(frozen=True, slots=True)
class Interval:
    low: Fraction
    high: Fraction
    probability: Fraction
    anchor: Solution
    rate: tuple[Fraction, ...]

    def profile(self, oracle: Oracle, probability: Fraction):
        if not self.low <= probability <= self.high:
            raise ValueError("lock is outside the certified interval")
        distance = probability - self.probability
        left = self.anchor.left
        if distance:
            left = tuple(x + distance * slope for x, slope in zip(left, self.rate, strict=True))
        return oracle.profile(left, self.anchor.right)


def intersect(low, high, anchor, value, rate):
    if value < 0:
        raise CertificateError("an anchor constraint has negative slack")
    if rate > 0:
        low = max(low, anchor - value / rate)
    elif rate < 0:
        high = min(high, anchor - value / rate)
    return low, high


def certify(oracle: Oracle, name: str, probability: Fraction, anchor: Solution) -> Interval:
    edit_row = oracle.left.root_locks[name]
    lower_slacks = [
        dot(payoff, anchor.left) - dot(column, anchor.lower)
        for payoff, column in zip(oracle.by_right, oracle.right.columns, strict=True)
    ]
    positive = [i for i, x in enumerate(anchor.left) if x > ZERO]
    tight = [
        i for i, (column, payoff) in enumerate(zip(oracle.left.columns, oracle.by_left, strict=True))
        if dot(column, anchor.upper) == dot(payoff, anchor.right)
    ]

    def search(supported, include_tight):
        variables = {i: col for col, i in enumerate(supported)}
        width = len(variables)
        equations = [
            ({variables[i]: coefficient for i, coefficient in row.items() if i in variables}, int(r == edit_row))
            for r, row in enumerate(oracle.left.rows)
        ]
        for j, (payoff, column) in enumerate(zip(oracle.by_right, oracle.right.columns, strict=True)):
            if anchor.right[j] > ZERO or (include_tight and lower_slacks[j] == ZERO):
                equation = {variables[i]: -coefficient for i, coefficient in payoff.items() if i in variables}
                equation.update({width + i: coefficient for i, coefficient in column.items()})
                equations.append((equation, 0))

        try:
            solution = exact_system(equations, [0] * (width + len(anchor.lower)))
        except CertificateError:
            return None
        rate = tuple(solution[variables[i]] if i in variables else ZERO for i in range(len(anchor.left)))
        lower_rate = solution[width:]
        low, high = ZERO, ONE
        for x, slope in zip(anchor.left, rate, strict=True):
            low, high = intersect(low, high, probability, x, slope)
        for payoff, column, slack in zip(oracle.by_right, oracle.right.columns, lower_slacks, strict=True):
            slope = dot(payoff, rate) - dot(column, lower_rate)
            low, high = intersect(low, high, probability, slack, slope)
        return Interval(low, high, probability, anchor, rate)

    for supported in (positive, tight) if positive != tight else (positive,):
        for include_tight in (True, False):
            result = search(supported, include_tight)
            if result is not None and result.low < result.high:
                return result
    return Interval(probability, probability, probability, anchor, (ZERO,) * len(anchor.left))


class Solver:
    def __init__(self, game, prior: int, player: str, name: str):
        if player not in ("a", "b"):
            raise ValueError("player must be a or b")
        game = apply_locks(game, [(player, name, Fraction(1, 2))])
        self.oracle = Oracle(game, prior, reverse=player == "b")
        if name not in self.oracle.left.root_locks:
            raise ValueError("the changing lock must be at an early decision with no previous own action")
        self.player = player
        self.name = name
        self.intervals: list[Interval] = []
        self.solves = 0

    def interval(self, probability: Fraction) -> Interval:
        if not isinstance(probability, (int, Fraction)) or not ZERO <= probability <= ONE:
            raise ValueError("lock must be a rational probability in [0, 1]")
        for found in reversed(self.intervals):
            if found.low <= probability <= found.high:
                return found
        anchor = self.oracle.solve((self.name, probability))
        self.solves += 1
        found = certify(self.oracle, self.name, probability, anchor)
        self.intervals.append(found)
        return found

    def checked(self, probability: Fraction, interval: Interval):
        profile = interval.profile(self.oracle, probability)
        verified = audit(self.oracle.game, self.oracle.prior, profile, (self.player, self.name, probability))
        if verified.first_gain or verified.second_gain:
            raise CertificateError("reused strategy failed the exact full-game audit")
        return profile, verified


def check():
    audited, moved = 0, 0
    for types, seed, player in product((1, 2, 4), (19, 54, 725), ("a", "b")):
        prior = (13 * seed) % (PRIOR_TICKS + 1)
        game = make_game(types, seed, True)
        name = "route.0" if player == "a" else "response.0.0"
        solver = Solver(game, prior, player, name)
        for q in (ZERO, ONE, Fraction(1, 7), Fraction(5, 12), Fraction(1, 2), Fraction(7, 9)):
            interval = solver.interval(q)
            for value in {q, interval.low, interval.high, (interval.low + interval.high) / 2}:
                _, verified = solver.checked(value, interval)
                changed = apply_locks(game, [(player, name, value)])
                fresh = Oracle(changed, prior).solve().verified
                if fresh != verified:
                    raise AssertionError("reused profile disagrees with a fresh full-game solve")
                audited += 1
                moved += value != interval.probability
    if not moved:
        raise AssertionError("test never reused a solved lock at a different probability")
    print(f"Verified {audited} full-game profiles, including {moved} reused at different lock probabilities.")
    print("Both players' early locks and the rational endpoints were checked.")


def time_direct(game, prior, player, name, probabilities):
    start = perf_counter_ns()
    game = apply_locks(game, [(player, name, Fraction(1, 2))])
    oracle = Oracle(game, prior, reverse=player == "b")
    values = [oracle.solve((name, probability)).verified.value for probability in probabilities]
    return values, (perf_counter_ns() - start) / 1_000_000


def time_cached(game, prior, player, name, probabilities):
    start = perf_counter_ns()
    solver = Solver(game, prior, player, name)
    values, hits = [], []
    for index, probability in enumerate(probabilities):
        begin = perf_counter_ns()
        before = solver.solves
        interval = solver.interval(probability)
        _, verified = solver.checked(probability, interval)
        values.append(verified.value)
        end = perf_counter_ns()
        if index == 0:
            first_ms = (end - start) / 1_000_000
        if before == solver.solves:
            hits.append((end - begin) / 1000)
    return values, solver, first_ms, (perf_counter_ns() - start) / 1_000_000, hits


def benchmark(trials: int, queries: int):
    print(
        "types,player,trace,seed,queries,direct_ms,cached_ms,cached_first_ms,cached_solves,"
        "optimizer_attempts,hit_median_us",
        flush=True,
    )
    for types, player, trace in product((2, 4, 8), ("a", "b"), ("near", "sweep")):
        name = "route.0" if player == "a" else "response.0.0"
        for trial in range(trials):
            seed = 701 + trial
            prior = PRIOR_TICKS // 2
            game = make_game(types, seed, True)
            probabilities = [Fraction(p, PRIOR_TICKS) for p in make_trace(trace, queries, seed)]
            if trial % 2:
                values, solver, first, cached, hits = time_cached(game, prior, player, name, probabilities)
                expected, direct = time_direct(game, prior, player, name, probabilities)
            else:
                expected, direct = time_direct(game, prior, player, name, probabilities)
                values, solver, first, cached, hits = time_cached(game, prior, player, name, probabilities)
            if expected != values:
                raise AssertionError("values changed with certificate reuse")
            record = (
                types, player, trace, seed, queries, direct, cached, first, solver.solves,
                solver.oracle.attempts, median(hits) if hits else "",
            )
            print(",".join(f"{x:.6f}" if isinstance(x, float) else str(x) for x in record), flush=True)


def behaviors(tree, realization, override=None):
    for decision in tree.decisions:
        first, second = decision.actions
        reach = realization[first] + realization[second]
        if reach:
            yield decision.name, realization[second] / reach
        else:
            lock = effective_lock(decision, override)
            yield decision.name, ZERO if lock is None else lock


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("check", "query", "bench"))
    parser.add_argument("--types", default=4, type=int)
    parser.add_argument("--seed", default=19, type=int)
    parser.add_argument("--prior", default=2048, type=int)
    parser.add_argument("--early-lock", nargs=2, default=["a", "route.0"], metavar=("PLAYER", "DECISION"))
    parser.add_argument("--lock", nargs=3, action="append", metavar=("PLAYER", "DECISION", "PROB"), default=[])
    parser.add_argument("--prob", action="append", type=Fraction)
    parser.add_argument("--trials", default=3, type=int)
    parser.add_argument("--queries", default=24, type=int)
    args = parser.parse_args()
    if min(args.types, args.trials) < 1 or args.queries < 2:
        parser.error("positive types, trials and at least two benchmark queries are required")
    try:
        if args.command == "check":
            check()
        elif args.command == "bench":
            benchmark(args.trials, args.queries)
        else:
            player, name = args.early_lock
            game = apply_locks(make_game(args.types, args.seed), args.lock)
            solver = Solver(game, args.prior, player, name)
            for probability in args.prob or [Fraction(1, 2)]:
                interval = solver.interval(probability)
                profile, verified = solver.checked(probability, interval)
                print(f"Lock {player} {name} at {probability}, certified interval [{interval.low}, {interval.high}]")
                for key, tree, realization in (("a", solver.oracle.game.first, profile.first),
                                               ("b", solver.oracle.game.second, profile.second)):
                    edit = (name, probability) if key == player else None
                    print(f"Player {key.upper()} action-1 probabilities",
                          " ".join(f"{key}={value}" for key, value in behaviors(tree, realization, edit)))
                print(f"Value {verified.value}, exact whole-game exploitability {verified.exploitability} points")
            print(f"Optimizer solves {solver.solves}")
    except (ValueError, ZeroDivisionError, CertificateError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
