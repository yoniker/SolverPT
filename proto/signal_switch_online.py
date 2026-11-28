"""Solve the requested prior and reuse certified intervals in an offline points game."""

import argparse
from dataclasses import dataclass, replace
from fractions import Fraction
from math import ceil, floor
from random import Random
from statistics import median
from time import perf_counter_ns

from signal_switch_oracle import (
    ONE,
    PRIOR_TICKS,
    SHAPES,
    ZERO,
    CertificateError,
    Equilibrium,
    Mode,
    Oracle,
    Profile,
    audit,
    audit_integers,
    common_denominator,
    fixture,
    make_mode,
    prior_weights,
    reconstruct,
)


@dataclass(frozen=True, slots=True)
class Mass:
    row: int
    initial: Fraction
    rate: Fraction


@dataclass(frozen=True, slots=True)
class Region:
    low: int
    high: int
    anchor: Equilibrium
    moving: tuple[Mass, ...]

    def profile(self, prior: int) -> Profile:
        if not self.low <= prior <= self.high:
            raise ValueError("prior is outside the certified region")
        if prior == self.anchor.prior or not self.moving:
            return self.anchor.profile
        weights = prior_weights(prior)
        first = list(self.anchor.profile.first)
        per_setup = len(first) // 2
        delta = prior - self.anchor.prior
        for move in self.moving:
            weight = weights[move.row // per_setup]
            if weight:
                first[move.row] = (move.initial + delta * move.rate) / weight
        return Profile(tuple(first), self.anchor.profile.second)


def restrict(low: int, high: int, prior: int, value: Fraction, rate: Fraction) -> tuple[int, int]:
    """Intersect the grid interval with value + rate * (tick - prior) >= 0."""
    if value < 0:
        raise CertificateError("anchor violates a required feasibility inequality")
    if rate > 0:
        low = max(low, prior + ceil(-value / rate))
    elif rate < 0:
        high = min(high, prior + floor(-value / rate))
    return low, high


def certify(oracle: Oracle, anchor: Equilibrium) -> Region:
    # Pure labels and locked mixes retain their behavior probabilities. A free
    # fractional choice has zero label advantage against this second policy.
    prior = anchor.prior
    weights = prior_weights(prior)
    types = oracle.mode.per_setup
    moves = tuple(
        row for row, probability in enumerate(anchor.profile.first)
        if oracle.rows[row].lock is None and ZERO < probability < ONE and weights[row // types]
    )
    varying = set(moves)
    initial = tuple(weights[row // types] * anchor.profile.first[row] for row in moves)
    scale, frozen = common_denominator(tuple(
        ZERO if row in varying else probability for row, probability in enumerate(anchor.profile.first)
    ))
    gradients = [[0] * oracle.signals for _ in range(2)]
    for row, (type_, delta, numerator) in enumerate(zip(oracle.rows, oracle.deltas, frozen)):
        for j, (base, change) in enumerate(zip(type_.labels[0].slopes, delta.slopes)):
            gradients[row // types][j] += base * scale + numerator * change

    mandatory = []
    tight = []
    conditions = []
    for j, (q, lock) in enumerate(zip(anchor.profile.second, oracle.mode.second_locks)):
        if lock is not None:
            continue
        coeffs = tuple(oracle.deltas[row].slopes[j] for row in moves)
        rate = Fraction(gradients[1][j] - gradients[0][j], scale)
        gradient = Fraction(weights[0] * gradients[0][j] + weights[1] * gradients[1][j], scale)
        gradient += sum(mass * coeff for mass, coeff in zip(initial, coeffs))
        if ZERO < q < ONE:
            mandatory.append((coeffs, -rate))
        elif gradient == 0:
            tight.append((coeffs, -rate))
        conditions.append((q, coeffs, gradient, rate))

    def extend(rates: tuple[Fraction, ...]) -> Region:
        low, high = 0, PRIOR_TICKS
        for row, mass, rate in zip(moves, initial, rates):
            group = row // types
            low, high = restrict(low, high, prior, mass, rate)
            low, high = restrict(low, high, prior, weights[group] - mass, (2 * group - 1) - rate)
        for q, coefficients, gradient, rate in conditions:
            derivative = rate + sum(a * b for a, b in zip(coefficients, rates))
            if q < ONE:
                low, high = restrict(low, high, prior, gradient, derivative)
            if q > ZERO:
                low, high = restrict(low, high, prior, -gradient, -derivative)
        if not low <= prior <= high:
            raise CertificateError("constructed region lost its anchor")
        return Region(low, high, anchor, tuple(Mass(*values) for values in zip(moves, initial, rates)))

    equations = (mandatory + tight, mandatory) if tight else (mandatory,)
    for system in equations:
        try:
            rates = reconstruct(system, [0] * len(moves))
        except CertificateError:
            continue
        region = extend(rates)
        if region.high > region.low:
            return region
    return Region(prior, prior, anchor, ())


class OnlineSolver:
    """Construct certificates only for priors a caller requests."""

    def __init__(self, mode: Mode):
        self.oracle = Oracle(mode, auditor=audit_integers)
        self.coverage: list[Region | None] = [None] * (PRIOR_TICKS + 1)
        self.solves = 0

    def region(self, prior: int) -> Region:
        prior_weights(prior)
        if self.coverage[prior] is not None:
            return self.coverage[prior]
        anchor = self.oracle.solve(prior)
        self.solves += 1
        region = certify(self.oracle, anchor)
        self.coverage[region.low : region.high + 1] = [region] * (region.high - region.low + 1)
        return region


def check():
    mode = fixture()
    solver = OnlineSolver(mode)
    count = 0
    for prior in range(PRIOR_TICKS + 1):
        region = solver.region(prior)
        result = audit(mode, prior, region.profile(prior))
        if result.exploitability or region.anchor.value_at(prior) != 5:
            raise AssertionError("invalid fixture certificate")
        count += 1
    for signals, shape, locked in (
        (2, "clustered", False),
        (4, "clustered", True),
        (8, "near-parallel", True),
        (16, "coincident", False),
    ):
        mode = make_mode(signals, 12, signals + 257, shape, locked)
        online = OnlineSolver(mode)
        direct = Oracle(mode)
        for prior in (0, 1, 515, 1200, 2048, 2456, 3521, 4095, 4096):
            region = online.region(prior)
            for tick in {prior, region.low, region.high, (region.low + region.high) // 2}:
                result = audit(mode, tick, region.profile(tick))
                if result.exploitability or region.anchor.value_at(tick) != direct.solve(tick).value_at(tick):
                    raise AssertionError("region disagrees with independent best responses")
                count += 1
    print(f"Verified {count} online profiles with the fractional reference.")


def make_trace(shape: str, count: int, seed: int) -> list[int]:
    rng = Random(seed + 459)
    if shape == "near":
        return [PRIOR_TICKS // 2 + rng.randrange(-64, 65) for _ in range(count)]
    if shape == "sweep":
        return [i * PRIOR_TICKS // (count - 1) for i in range(count)]
    return [rng.randrange(PRIOR_TICKS + 1) for _ in range(count)]


def time_direct(mode: Mode, priors: list[int]):
    started = perf_counter_ns()
    oracle = Oracle(mode, auditor=audit_integers)
    values = []
    for index, prior in enumerate(priors):
        values.append(oracle.solve(prior).value_at(prior))
        if index == 0:
            first_ms = (perf_counter_ns() - started) / 1_000_000
    return values, first_ms, (perf_counter_ns() - started) / 1_000_000


def time_online(mode: Mode, priors: list[int]):
    started = perf_counter_ns()
    solver = OnlineSolver(mode)
    chosen = []
    hits = []
    for index, prior in enumerate(priors):
        begin = perf_counter_ns()
        cached = solver.coverage[prior] is not None
        region = solver.region(prior)
        profile = region.profile(prior)
        verified = audit_integers(mode, prior, profile)
        if verified.exploitability:
            raise AssertionError("invalid integer certificate")
        chosen.append((prior, profile, region.anchor.value_at(prior)))
        end = perf_counter_ns()
        if index == 0:
            first_ms = (end - started) / 1_000_000
        if cached:
            hits.append((end - begin) / 1000)
    return solver, chosen, first_ms, (perf_counter_ns() - started) / 1_000_000, hits


def benchmark(trials: int, queries: int):
    print(
        "signals,types_per_setup,shape,locked,trace,seed,queries,direct_first_ms,online_first_ms,"
        "direct_total_ms,online_total_ms,online_solves,optimizer_attempts,covered_ticks,hit_median_us",
        flush=True,
    )
    for signals, shape, locked in (
        (2, "clustered", False),
        (8, "clustered", False),
        (16, "clustered", False),
        (8, "near-parallel", True),
        (16, "coincident", True),
    ):
        for trace in ("near", "sweep", "random"):
            for trial in range(trials):
                seed = 701 + trial
                per_setup = 16
                mode = make_mode(signals, per_setup, seed, shape, locked)
                priors = make_trace(trace, queries, seed)

                if trial % 2 == 0:
                    expected, direct_first, direct_total = time_direct(mode, priors)
                    online, chosen, online_first, online_total, hits = time_online(mode, priors)
                else:
                    online, chosen, online_first, online_total, hits = time_online(mode, priors)
                    expected, direct_first, direct_total = time_direct(mode, priors)
                for (prior, profile, value), reference in zip(chosen, expected):
                    if value != reference or audit(mode, prior, profile).exploitability:
                        raise AssertionError("online and reference solutions disagree")

                row = (
                    signals, per_setup, shape, int(locked), trace, seed, queries, direct_first, online_first,
                    direct_total, online_total, online.solves, online.oracle.attempts,
                    sum(region is not None for region in online.coverage), median(hits) if hits else "",
                )
                print(",".join(f"{x:.6f}" if isinstance(x, float) else str(x) for x in row), flush=True)


def lock_index(text: str, limit: int) -> int:
    index = int(text)
    if not 0 <= index < limit:
        raise ValueError("lock index is out of range")
    return index


def with_locks(mode: Mode, first_locks, second_locks) -> Mode:
    groups = [list(group) for group in mode.groups]
    second = list(mode.second_locks)
    for row, probability in first_locks:
        setup, local = divmod(lock_index(row, 2 * mode.per_setup), mode.per_setup)
        groups[setup][local] = replace(groups[setup][local], lock=Fraction(probability))
    for signal, probability in second_locks:
        second[lock_index(signal, len(second))] = Fraction(probability)
    return Mode(tuple(tuple(group) for group in groups), tuple(second))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("query", "check", "bench"))
    parser.add_argument("--signals", type=int, default=8)
    parser.add_argument("--types", type=int, default=16, help="types per setup")
    parser.add_argument("--seed", type=int, default=701)
    parser.add_argument("--prior", type=int, action="append", help="root probability in ticks out of 4096")
    parser.add_argument("--shape", choices=SHAPES, default="clustered")
    parser.add_argument("--lock-first", nargs=2, action="append", default=[], metavar=("ROW", "PROB"))
    parser.add_argument("--lock-second", nargs=2, action="append", default=[], metavar=("SIGNAL", "PROB"))
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--queries", type=int, default=48)
    args = parser.parse_args()
    if min(args.signals, args.types, args.trials) < 1 or args.queries < 2:
        parser.error("positive signals, types, trials and at least two queries are required")
    if args.command == "check":
        check()
    elif args.command == "bench":
        benchmark(args.trials, args.queries)
    else:
        try:
            mode = with_locks(
                make_mode(args.signals, args.types, args.seed, args.shape, False),
                args.lock_first,
                args.lock_second,
            )
            solver = OnlineSolver(mode)
            for prior in args.prior or [2048]:
                region = solver.region(prior)
                profile = region.profile(prior)
                result = audit_integers(mode, prior, profile)
                if result.exploitability:
                    raise CertificateError("displayed strategy failed audit")
                print(f"Prior {prior}, certified ticks [{region.low}, {region.high}]")
                print("First-player label probabilities", " ".join(str(p) for p in profile.first))
                print("Second-player label probabilities", " ".join(str(p) for p in profile.second))
                print(f"Exact mean exploitability {result.exploitability} points")
            print(f"Optimizer solves {solver.solves}")
        except (ValueError, ZeroDivisionError, CertificateError) as error:
            parser.error(str(error))


if __name__ == "__main__":
    main()
