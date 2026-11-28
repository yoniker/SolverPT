"""Reuse whole-game certificates across prior edits in Signal Routes."""

import argparse
from collections import defaultdict
from dataclasses import dataclass, replace
from fractions import Fraction
from statistics import median
from time import perf_counter_ns

from signal_routes import Equilibrium, Flow, Mode, Oracle, Profile, audit, audit_integers, make_mode
from signal_switch_online import make_trace, restrict
from signal_switch_oracle import ONE, PRIOR_TICKS, ZERO, CertificateError, prior_weights, reconstruct


@dataclass(frozen=True, slots=True)
class FlowRate:
    row: int
    rate: Flow


@dataclass(frozen=True, slots=True)
class Interval:
    low: int
    high: int
    anchor: Equilibrium
    moving_rows: tuple[FlowRate, ...]

    def profile(self, prior: int) -> Profile:
        if not self.low <= prior <= self.high:
            raise ValueError("outside the certified interval")
        if prior == self.anchor.prior or not self.moving_rows:
            return self.anchor.profile
        first = list(self.anchor.profile.first)
        types_per_setup = len(first) // 2
        current = prior_weights(prior)
        previous = prior_weights(self.anchor.prior)
        age = prior - self.anchor.prior
        for entry in self.moving_rows:
            group = entry.row // types_per_setup
            if current[group]:
                first[entry.row] = tuple(
                    (previous[group] * probability + age * rate) / current[group]
                    for probability, rate in zip(first[entry.row], entry.rate, strict=True)
                )
        return Profile(tuple(first), self.anchor.profile.second)

    def value(self, prior: int) -> Fraction:
        return sum(
            weight * value
            for weight, value in zip(prior_weights(prior), self.anchor.verified.setup_values, strict=True)
        ) / PRIOR_TICKS


@dataclass(frozen=True, slots=True)
class Transfer:
    mass: Fraction
    slope_change: tuple[int, ...]
    flow_change: Flow


def certify(oracle: Oracle, anchor: Equilibrium) -> Interval:
    prior = anchor.prior
    weights = prior_weights(prior)
    types = oracle.mode.per_setup
    gradients = [[0] * oracle.dimension for _ in range(2)]
    by_row = defaultdict(list)
    baseline_flows = {}
    transfers = []
    for row, (options, probabilities) in enumerate(zip(oracle.options, anchor.mixtures, strict=True)):
        group = row // types
        pivot = max(range(len(probabilities)), key=probabilities.__getitem__)
        base = options[pivot]
        for j, slope in enumerate(base.payoff.slopes):
            gradients[group][j] += slope
        for i, probability in enumerate(probabilities):
            if i == pivot or probability == ZERO or weights[group] == 0:
                continue
            other = options[i]
            by_row[row].append(len(transfers))
            baseline_flows[row] = base.flow
            transfers.append(Transfer(
                weights[group] * probability,
                tuple(a - b for a, b in zip(other.payoff.slopes, base.payoff.slopes, strict=True)),
                tuple(a - b for a, b in zip(other.flow, base.flow, strict=True)),
            ))

    mandatory, tight, conditions = [], [], []
    for j, (q, lock) in enumerate(zip(anchor.profile.second, oracle.mode.second_locks, strict=True)):
        if lock is not None:
            continue
        columns = tuple(transfer.slope_change[j] for transfer in transfers)
        initial = sum(w * gradient[j] for w, gradient in zip(weights, gradients, strict=True))
        initial += sum(transfer.mass * slope for transfer, slope in zip(transfers, columns, strict=True))
        rate = gradients[1][j] - gradients[0][j]
        if ZERO < q < ONE:
            mandatory.append((columns, -rate))
        elif initial == 0:
            tight.append((columns, -rate))
        conditions.append((q, columns, Fraction(initial), rate))

    def extend(rates: tuple[Fraction, ...]) -> Interval:
        low, high = 0, PRIOR_TICKS
        for transfer, rate in zip(transfers, rates, strict=True):
            low, high = restrict(low, high, prior, transfer.mass, rate)
        moving_rows = []
        for row, indices in by_row.items():
            group = row // types
            weight_rate = 2 * group - 1
            remainder = weights[group] - sum(transfers[i].mass for i in indices)
            remainder_rate = weight_rate - sum(rates[i] for i in indices)
            low, high = restrict(low, high, prior, remainder, remainder_rate)
            rate = tuple(
                weight_rate * base + sum(rates[i] * transfers[i].flow_change[j] for i in indices)
                for j, base in enumerate(baseline_flows[row])
            )
            moving_rows.append(FlowRate(row, rate))
        for q, columns, initial, rate in conditions:
            change = Fraction(rate) + sum(a * b for a, b in zip(columns, rates, strict=True))
            if q < ONE:
                low, high = restrict(low, high, prior, initial, change)
            if q > ZERO:
                low, high = restrict(low, high, prior, -initial, -change)
        if not low <= prior <= high:
            raise CertificateError("interval lost its verified anchor")
        return Interval(low, high, anchor, tuple(moving_rows))

    for equations in ((mandatory + tight, mandatory) if tight else (mandatory,)):
        try:
            rates = reconstruct(equations, [0] * len(transfers))
        except CertificateError:
            continue
        interval = extend(rates)
        if interval.high > interval.low:
            return interval
    return Interval(prior, prior, anchor, ())


class Solver:
    def __init__(self, mode: Mode):
        self.oracle = Oracle(mode, auditor=audit_integers)
        self.coverage: list[Interval | None] = [None] * (PRIOR_TICKS + 1)
        self.solves = 0

    def interval(self, prior: int) -> Interval:
        prior_weights(prior)
        found = self.coverage[prior]
        if found is not None:
            return found
        solved = self.oracle.solve(prior)
        interval = certify(self.oracle, solved)
        self.solves += 1
        self.coverage[interval.low : interval.high + 1] = [interval] * (interval.high - interval.low + 1)
        return interval


def route_changed(profile: Profile, original: Profile) -> bool:
    return any(a[2] + a[3] != b[2] + b[3] for a, b in zip(profile.first, original.first, strict=True))


def audit_result(mode: Mode, prior: int, interval: Interval, reference=None):
    profile = interval.profile(prior)
    exact = audit(mode, prior, profile)
    if exact.exploitability or exact != audit_integers(mode, prior, profile):
        raise AssertionError("a cached strategy failed the full-game audit")
    if reference is not None and interval.value(prior) != reference:
        raise AssertionError("cached value differs from the direct solve")
    return profile


def check():
    profiles, changed = 0, 0
    for signals, locked in ((1, False), (2, True), (4, False), (8, True)):
        for seed in (183, 450, 789):
            mode = make_mode(signals, 8, seed, locked)
            solver = Solver(mode)
            direct = Oracle(mode)
            for prior in (0, 1, 515, 1200, 2048, 2420, 3653, 4095, 4096):
                interval = solver.interval(prior)
                for p in {prior, interval.low, interval.high, (interval.low + interval.high) // 2}:
                    profile = audit_result(mode, p, interval, direct.solve(p).value)
                    changed += route_changed(profile, interval.anchor.profile)
                    profiles += 1
    if not changed:
        raise AssertionError("tests did not exercise changing public route choices")
    mode = make_mode(2, 8, 183, False)
    p = PRIOR_TICKS // 2
    before = Solver(mode).interval(p).profile(p)
    reached_route = int(sum(before.first[0][2:]) == ONE)
    b = before.first[0][2 * reached_route + 1]
    edits = (
        (((0, ONE if sum(before.first[0][2:]) != ONE else ZERO),), (), ()),
        ((), ((0, reached_route, ZERO if b else ONE),), ()),
        ((), (), ((0, 0, ZERO if before.second[0] else ONE),)),
    )
    for locks in edits:
        changed_mode = with_locks(mode, *locks)
        try:
            audit(changed_mode, p, before)
        except CertificateError:
            pass
        else:
            raise AssertionError("the old strategy should fail the changed lock")
        audit_result(changed_mode, p, Solver(changed_mode).interval(p))
    print(f"Verified {profiles} cached profiles, including {changed} with changed route probabilities.")
    print("Re-solved after changing each kind of lock.")


def time_direct(mode: Mode, priors: list[int]):
    start = perf_counter_ns()
    oracle = Oracle(mode, auditor=audit_integers)
    values = []
    for index, prior in enumerate(priors):
        values.append(oracle.solve(prior).value)
        if index == 0:
            first = (perf_counter_ns() - start) / 1_000_000
    return values, first, (perf_counter_ns() - start) / 1_000_000


def time_cached(mode: Mode, priors: list[int]):
    start = perf_counter_ns()
    solver = Solver(mode)
    intervals, hits = [], []
    for index, prior in enumerate(priors):
        hit = solver.coverage[prior] is not None
        begin = perf_counter_ns()
        interval = solver.interval(prior)
        profile = interval.profile(prior)
        if audit_integers(mode, prior, profile).exploitability:
            raise AssertionError("displayed strategy failed the exact audit")
        intervals.append(interval)
        end = perf_counter_ns()
        if index == 0:
            first = (end - start) / 1_000_000
        if hit:
            hits.append((end - begin) / 1000)
    return solver, intervals, first, (perf_counter_ns() - start) / 1_000_000, hits


def benchmark(trials: int, queries: int):
    print(
        "signals_per_route,types_per_setup,locked,trace,seed,queries,direct_first_ms,cached_first_ms,"
        "direct_total_ms,cached_total_ms,cached_solves,optimizer_attempts,hit_median_us,changed_routes",
        flush=True,
    )
    for signals, types, locked in ((2, 16, False), (4, 16, True), (8, 16, True), (8, 32, False)):
        for trace in ("near", "sweep"):
            for trial in range(trials):
                seed = 701 + trial
                mode = make_mode(signals, types, seed, locked)
                priors = make_trace(trace, queries, seed)
                if trial % 2:
                    solver, intervals, cached_first, cached_total, hits = time_cached(mode, priors)
                    values, direct_first, direct_total = time_direct(mode, priors)
                else:
                    values, direct_first, direct_total = time_direct(mode, priors)
                    solver, intervals, cached_first, cached_total, hits = time_cached(mode, priors)
                changed = 0
                for prior, interval, value in zip(priors, intervals, values, strict=True):
                    profile = audit_result(mode, prior, interval, value)
                    changed += route_changed(profile, interval.anchor.profile)
                row = (
                    signals, types, int(locked), trace, seed, queries, direct_first, cached_first,
                    direct_total, cached_total, solver.solves, solver.oracle.attempts,
                    median(hits) if hits else "", changed,
                )
                print(",".join(f"{x:.6f}" if isinstance(x, float) else str(x) for x in row), flush=True)


def lock_index(value, count: int) -> int:
    index = int(value)
    if not 0 <= index < count:
        raise ValueError("lock index is out of range")
    return index


def with_locks(mode: Mode, route_locks, label_locks, response_locks) -> Mode:
    rows = list(mode.rows)
    second = list(mode.second_locks)
    for row, probability in route_locks:
        i = lock_index(row, len(rows))
        rows[i] = replace(rows[i], route_lock=Fraction(probability))
    for row, route, probability in label_locks:
        i = lock_index(row, len(rows))
        locks = list(rows[i].label_locks)
        locks[lock_index(route, 2)] = Fraction(probability)
        rows[i] = replace(rows[i], label_locks=tuple(locks))
    for route, signal, probability in response_locks:
        i = mode.signals * lock_index(route, 2) + lock_index(signal, mode.signals)
        second[i] = Fraction(probability)
    return Mode((tuple(rows[:mode.per_setup]), tuple(rows[mode.per_setup:])), tuple(second))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("query", "check", "bench"))
    parser.add_argument("--signals", type=int, default=4, help="private signals per route")
    parser.add_argument("--types", type=int, default=8, help="types per setup")
    parser.add_argument("--seed", type=int, default=183)
    parser.add_argument("--prior", action="append", type=int)
    parser.add_argument("--lock-route", nargs=2, action="append", default=[], metavar=("TYPE", "PROB"))
    parser.add_argument("--lock-label", nargs=3, action="append", default=[], metavar=("TYPE", "ROUTE", "PROB"))
    parser.add_argument("--lock-response", nargs=3, action="append", default=[], metavar=("ROUTE", "SIGNAL", "PROB"))
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--queries", type=int, default=32)
    args = parser.parse_args()
    if min(args.signals, args.types, args.trials) < 1 or args.queries < 2:
        parser.error("positive signals, types, trials, and at least two queries are required")
    if args.command == "check":
        check()
    elif args.command == "bench":
        benchmark(args.trials, args.queries)
    else:
        try:
            mode = with_locks(
                make_mode(args.signals, args.types, args.seed, False),
                args.lock_route, args.lock_label, args.lock_response,
            )
            solver = Solver(mode)
            for p in args.prior or [2048]:
                interval = solver.interval(p)
                profile = interval.profile(p)
                verified = audit_integers(mode, p, profile)
                if verified.exploitability:
                    raise CertificateError("displayed strategy failed the full-game audit")
                print(f"Prior {p}, certified ticks [{interval.low}, {interval.high}]")
                print(
                    "First-player route-and-label flows",
                    " ".join("(" + ", ".join(str(q) for q in flow) + ")" for flow in profile.first),
                )
                print("Second-player label probabilities", " ".join(str(q) for q in profile.second))
                print(f"Exact full-game exploitability {verified.exploitability} fictional points")
            print(f"Optimizer solves {solver.solves}")
        except (ValueError, ZeroDivisionError, CertificateError) as error:
            parser.error(str(error))


if __name__ == "__main__":
    main()
