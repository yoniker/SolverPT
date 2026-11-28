"""Prepare exact strategy intervals for Signal Switch, an offline points game."""

import argparse
from bisect import bisect_right
from dataclasses import dataclass
from random import Random
from time import perf_counter_ns

from signal_switch_oracle import (
    PRIOR_TICKS,
    SHAPES,
    Equilibrium,
    Mode,
    Oracle,
    Profile,
    audit,
    fixture,
    make_mode,
    prior_weights,
)


@dataclass(frozen=True, slots=True)
class Interval:
    left: Equilibrium
    right: Equilibrium
    support: Equilibrium

    def at(self, prior: int) -> Profile:
        """Interpolate first-player realization mass while keeping the second policy fixed."""
        lo, hi = self.left.prior, self.right.prior
        if not lo <= prior <= hi:
            raise ValueError("prior lies outside this interval")
        a, b = self.left.profile.first, self.right.profile.first
        if prior == lo:
            return Profile(a, self.support.profile.second)
        if prior == hi:
            return Profile(b, self.support.profile.second)
        left_mass = tuple((hi - prior) * w for w in prior_weights(lo))
        right_mass = tuple((prior - lo) * w for w in prior_weights(hi))
        total = tuple(x + y for x, y in zip(left_mass, right_mass))
        first = []
        per_setup = len(a) // 2
        for index, (x, y) in enumerate(zip(a, b, strict=True)):
            z = index // per_setup
            if x == y or total[z] == 0:
                first.append(x)
            else:
                first.append((left_mass[z] * x + right_mass[z] * y) / total[z])
        return Profile(tuple(first), self.support.profile.second)


def shared_support(left: Equilibrium, right: Equilibrium) -> Equilibrium | None:
    if left.value_at(right.prior) == right.value_at(right.prior):
        return left
    if right.value_at(left.prior) == left.value_at(left.prior):
        return right
    return None


def intersect(left: Equilibrium, right: Equilibrium) -> int:
    lo, hi = left.prior, right.prior
    at_lo = right.value_at(lo) - left.value_at(lo)
    at_hi = left.value_at(hi) - right.value_at(hi)
    location = lo + (hi - lo) * at_lo / (at_lo + at_hi)
    return max(lo + 1, min(hi - 1, location.numerator // location.denominator))


class Schedule:
    def __init__(self, oracle: Oracle, method: str = "crossing"):
        if method not in ("crossing", "midpoint"):
            raise ValueError("unknown interval preparation method")
        attempts_before = oracle.attempts
        stack = [(oracle.solve(0), oracle.solve(PRIOR_TICKS))]
        self.solves = 2
        intervals: list[Interval] = []

        def keep(interval: Interval):
            if intervals:
                previous = intervals[-1]
                if interval.right.prior <= previous.right.prior:
                    return
                if interval.left.prior > previous.right.prior + 1:
                    raise RuntimeError("uncovered prior ticks")
                if interval.support.profile.second == previous.support.profile.second:
                    intervals[-1] = Interval(previous.left, interval.right, previous.support)
                    return
                if previous.left.prior == previous.right.prior == interval.left.prior:
                    intervals.pop()
            intervals.append(interval)

        while stack:
            left, right = stack.pop()
            support = shared_support(left, right)
            if support is not None:
                keep(Interval(left, right, support))
                continue
            lo, hi = left.prior, right.prior
            if hi == lo + 1:
                keep(Interval(left, left, left))
                keep(Interval(right, right, right))
                continue
            prior = intersect(left, right) if method == "crossing" else (lo + hi) // 2
            middle = oracle.solve(prior)
            self.solves += 1

            # Prefer an already selected minimizing policy at an exact tie.
            # The maximizing policy from the fresh solve pairs with either minimizer.
            value = middle.value_at(prior)
            for known in (left, right):
                if known.value_at(prior) == value:
                    middle = Equilibrium(
                        prior, Profile(middle.profile.first, known.profile.second), known.setup_values
                    )
                    break
            stack.append((middle, right))
            stack.append((left, middle))

        if intervals[0].left.prior != 0 or intervals[-1].right.prior != PRIOR_TICKS:
            raise RuntimeError("incomplete prior schedule")
        self.intervals = tuple(intervals)
        self.starts = tuple(interval.left.prior for interval in intervals)
        self.optimizer_attempts = oracle.attempts - attempts_before

    def interval(self, prior: int) -> Interval:
        prior_weights(prior)
        return self.intervals[bisect_right(self.starts, prior) - 1]

    def profile(self, prior: int) -> Profile:
        return self.interval(prior).at(prior)


def check_profile(mode: Mode, prior: int, profile: Profile):
    result = audit(mode, prior, profile)
    if result.first_gain or result.second_gain:
        raise AssertionError(f"prior {prior} has deviation gains {result.first_gain}, {result.second_gain}")
    return result


def check():
    simple = fixture()
    stable = Schedule(Oracle(simple))
    if len(stable.intervals) != 1 or stable.solves != 2:
        raise AssertionError("the constant fixture needs only the endpoint solves")
    count = 0
    for prior in range(PRIOR_TICKS + 1):
        check_profile(simple, prior, stable.profile(prior))
        count += 1

    for signals, shape, locked in (
        (2, "clustered", False),
        (3, "clustered", True),
        (8, "near-parallel", True),
        (12, "coincident", False),
    ):
        mode = make_mode(signals, 8, 79 + signals, shape, locked)
        crossing = Schedule(Oracle(mode), "crossing")
        midpoint = Schedule(Oracle(mode), "midpoint")
        direct = Oracle(mode)
        priors = {0, 1, 14, 123, 1024, 2048, 3312, 4095, 4096}
        for schedule in (crossing, midpoint):
            for interval in schedule.intervals:
                lo, hi = interval.left.prior, interval.right.prior
                priors.update((lo, hi, (lo + hi) // 2))
        for prior in sorted(priors):
            value = direct.solve(prior).value_at(prior)
            for schedule in (crossing, midpoint):
                result = check_profile(mode, prior, schedule.profile(prior))
                if result.setup_values != schedule.interval(prior).support.setup_values:
                    raise AssertionError("stored support and shown strategy disagree")
                if schedule.interval(prior).support.value_at(prior) != value:
                    raise AssertionError("prepared value disagrees with a fresh solve")
                count += 1
    print(f"Verified {count} prepared profiles, including every tick of the constant fixture.")


def benchmark(trials: int, queries: int):
    print(
        "signals,types_per_setup,shape,locked,seed,direct_ms,crossing_build_ms,crossing_solves,"
        "crossing_attempts,crossing_intervals,midpoint_build_ms,midpoint_solves,midpoint_attempts,"
        "midpoint_intervals,lookup_us,profile_us,full_audit_us"
    )
    for signals, shape, locked in (
        (2, "clustered", False),
        (4, "clustered", False),
        (8, "clustered", False),
        (16, "clustered", False),
        (8, "near-parallel", True),
        (16, "coincident", True),
    ):
        for trial in range(trials):
            seed = 701 + trial
            per_setup = 16
            mode = make_mode(signals, per_setup, seed, shape, locked)
            rng = Random(seed + 1)
            priors = [0, PRIOR_TICKS] + [rng.randrange(PRIOR_TICKS + 1) for _ in range(queries - 2)]
            direct = Oracle(mode)
            start = perf_counter_ns()
            expected = [direct.solve(p).value_at(p) for p in priors]
            direct_ms = (perf_counter_ns() - start) / (1_000_000 * queries)
            compiled = {}
            for method in ("crossing", "midpoint") if trial % 2 == 0 else ("midpoint", "crossing"):
                start = perf_counter_ns()
                schedule = Schedule(Oracle(mode), method)
                compiled[method] = (schedule, (perf_counter_ns() - start) / 1_000_000)

            crossing, crossing_ms = compiled["crossing"]
            midpoint, midpoint_ms = compiled["midpoint"]
            start = perf_counter_ns()
            intervals = [crossing.interval(p) for p in priors]
            found = perf_counter_ns()
            profiles = [interval.at(p) for interval, p in zip(intervals, priors)]
            shown = perf_counter_ns()
            for p, profile in zip(priors, profiles):
                check_profile(mode, p, profile)
            checked = perf_counter_ns()
            for p, value in zip(priors, expected):
                for schedule in (crossing, midpoint):
                    if schedule.interval(p).support.value_at(p) != value:
                        raise AssertionError("prepared values disagree with a fresh solve")
                check_profile(mode, p, midpoint.profile(p))

            row = (
                signals, per_setup, shape, int(locked), seed, direct_ms, crossing_ms,
                crossing.solves, crossing.optimizer_attempts, len(crossing.intervals), midpoint_ms,
                midpoint.solves, midpoint.optimizer_attempts, len(midpoint.intervals),
                (found - start) / (1000 * queries), (shown - found) / (1000 * queries),
                (checked - shown) / (1000 * queries),
            )
            print(",".join(f"{x:.6f}" if isinstance(x, float) else str(x) for x in row), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("query", "check", "bench"))
    parser.add_argument("--signals", type=int, default=8)
    parser.add_argument("--types", type=int, default=16, help="types per setup")
    parser.add_argument("--seed", type=int, default=701)
    parser.add_argument("--prior", type=int, default=2048, help="root probability in ticks out of 4096")
    parser.add_argument("--shape", choices=SHAPES, default="clustered")
    parser.add_argument("--locked", action="store_true")
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--queries", type=int, default=32)
    args = parser.parse_args()
    if min(args.signals, args.types, args.trials) < 1 or args.queries < 2:
        parser.error("positive signals, types, trials and at least two queries are required")
    if args.command == "check":
        check()
    elif args.command == "bench":
        benchmark(args.trials, args.queries)
    else:
        mode = make_mode(args.signals, args.types, args.seed, args.shape, args.locked)
        schedule = Schedule(Oracle(mode))
        interval = schedule.interval(args.prior)
        profile = interval.at(args.prior)
        check_profile(mode, args.prior, profile)
        print(f"Prepared {len(schedule.intervals)} intervals with {schedule.solves} optimizer solves.")
        print(f"Prior {args.prior} lies in [{interval.left.prior}, {interval.right.prior}].")
        print("Second-player probabilities", " ".join(str(q) for q in profile.second))
        print(f"First-player value {interval.support.value_at(args.prior)} fictional points")
        print("Exact mean exploitability 0 points")


if __name__ == "__main__":
    main()
