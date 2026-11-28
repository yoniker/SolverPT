"""An exact-audited two-stage game played for fictional points."""

import argparse
from dataclasses import dataclass, replace
from fractions import Fraction
from itertools import product
from math import lcm
from random import Random
from time import perf_counter_ns

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import csr_matrix

from signal_switch_oracle import (
    ONE,
    PRIOR_TICKS,
    ZERO,
    Audit,
    CertificateError,
    Form,
    common_denominator,
    make_mode as make_single_stage,
    prior_weights,
    reconstruct,
)


Flow = tuple[Fraction, Fraction, Fraction, Fraction]


@dataclass(frozen=True, slots=True)
class Type:
    branches: tuple[tuple[Form, Form], tuple[Form, Form]]
    route_lock: Fraction | None = None
    label_locks: tuple[Fraction | None, Fraction | None] = (None, None)


@dataclass(frozen=True, slots=True)
class Mode:
    groups: tuple[tuple[Type, ...], tuple[Type, ...]]
    second_locks: tuple[Fraction | None, ...]

    def __post_init__(self):
        if len(self.groups) != 2 or not self.groups[0] or len(self.groups[0]) != len(self.groups[1]):
            raise ValueError("both setups need the same positive number of types")
        if not self.signals or len(self.second_locks) != 2 * self.signals:
            raise ValueError("both routes need the same number of signals")
        for row in self.rows:
            if len(row.branches) != 2 or len(row.label_locks) != 2:
                raise ValueError("each type needs two routes")
            for branch in row.branches:
                if len(branch) != 2 or any(len(form.slopes) != self.signals for form in branch):
                    raise ValueError("each branch needs two labels with a slope for every signal")
                if any(not isinstance(v, int) for form in branch for v in (form.offset, *form.slopes)):
                    raise ValueError("payoff coefficients must be integers")
            validate_locks((row.route_lock, *row.label_locks))
        validate_locks(self.second_locks)

    @property
    def signals(self) -> int:
        return len(self.second_locks) // 2

    @property
    def per_setup(self) -> int:
        return len(self.groups[0])

    @property
    def rows(self) -> tuple[Type, ...]:
        return self.groups[0] + self.groups[1]


def validate_locks(locks):
    if any(
        lock is not None and (not isinstance(lock, (int, Fraction)) or not ZERO <= lock <= ONE)
        for lock in locks
    ):
        raise ValueError("locks must be rational probabilities in [0, 1]")


def make_mode(signals: int, per_setup: int, seed: int, locked: bool) -> Mode:
    a = make_single_stage(signals, per_setup, seed, "clustered", False)
    b = make_single_stage(signals, per_setup, seed + 1937, "clustered", False)
    rng = Random(seed + 235)
    groups = []
    for z, (left, right) in enumerate(zip(a.groups, b.groups, strict=True)):
        group = []
        for i, (x, y) in enumerate(zip(left, right, strict=True)):
            route = rng.choice((ZERO, ONE, Fraction(3, 8))) if locked and (i + z) % 5 == 0 else None
            label_a = Fraction(1, 3) if locked and (i + z) % 7 == 1 else None
            label_b = Fraction(5, 8) if locked and (i + z) % 7 == 2 else None
            group.append(Type((x.labels, y.labels), route, (label_a, label_b)))
        groups.append(tuple(group))
    locks = [None] * (2 * signals)
    if locked:
        locks[seed % signals] = Fraction(3, 8)
        locks[signals + (seed + 1) % signals] = Fraction(1, 4)
    return Mode(tuple(groups), tuple(locks))


@dataclass(frozen=True, slots=True)
class Profile:
    first: tuple[Flow, ...]
    second: tuple[Fraction, ...]


def is_probability(value) -> bool:
    return isinstance(value, (int, Fraction)) and ZERO <= value <= ONE


def validate_profile(mode: Mode, profile: Profile):
    if len(profile.first) != 2 * mode.per_setup or len(profile.second) != 2 * mode.signals:
        raise CertificateError("invalid two-stage profile shape")
    for lock, q in zip(mode.second_locks, profile.second, strict=True):
        if not is_probability(q) or (lock is not None and lock != q):
            raise CertificateError("invalid second-player probability or lock")
    for row, flow in zip(mode.rows, profile.first, strict=True):
        if len(flow) != 4 or any(not is_probability(p) for p in flow) or sum(flow) != ONE:
            raise CertificateError("invalid first-player realization flow")
        if row.route_lock is not None and flow[2] + flow[3] != row.route_lock:
            raise CertificateError("violated first-player route lock")
        for route, lock in enumerate(row.label_locks):
            if lock is not None and flow[2 * route + 1] != lock * sum(flow[2 * route : 2 * route + 2]):
                raise CertificateError("violated first-player label lock")


def best_choice(a, b, lock):
    return max(a, b) if lock is None else (ONE - lock) * a + lock * b


def audit(mode: Mode, prior: int, profile: Profile) -> Audit:
    """Traverse both public routes, including routes the shown type never takes."""
    validate_profile(mode, profile)
    weights = prior_weights(prior)
    signals = mode.signals
    payoff = ZERO
    maxima = [ZERO, ZERO]
    gradient = [ZERO] * (2 * signals)
    for i, (row, flow) in enumerate(zip(mode.rows, profile.first, strict=True)):
        group = i // mode.per_setup
        weight = weights[group]
        branches = []
        for route, labels in enumerate(row.branches):
            begin = route * signals
            q = profile.second[begin : begin + signals]
            a, b = (label.at(q) for label in labels)
            branches.append(best_choice(a, b, row.label_locks[route]))
            a_mass = weight * flow[2 * route]
            b_mass = weight * flow[2 * route + 1]
            payoff += a_mass * a + b_mass * b
            for j, (a_slope, b_slope) in enumerate(zip(labels[0].slopes, labels[1].slopes, strict=True)):
                gradient[begin + j] += a_mass * a_slope + b_mass * b_slope
        maxima[group] += best_choice(*branches, row.route_lock)
    best_first = sum(w * maximum for w, maximum in zip(weights, maxima, strict=True))
    second_gain = sum(
        q * slope - min(ZERO, slope)
        for q, slope, lock in zip(profile.second, gradient, mode.second_locks, strict=True)
        if lock is None
    )
    denominator = PRIOR_TICKS * mode.per_setup
    return Audit(
        (best_first - payoff) / denominator,
        Fraction(second_gain) / denominator,
        tuple(value / mode.per_setup for value in maxima),
    )


def mixed_integer(a: int, b: int, lock: Fraction | None) -> int:
    if lock is None:
        return max(a, b)
    numerator = (lock.denominator - lock.numerator) * a + lock.numerator * b
    value, remainder = divmod(numerator, lock.denominator)
    if remainder:
        raise CertificateError("audit payoff scale does not cover a lock")
    return value


def audit_integers(mode: Mode, prior: int, profile: Profile) -> Audit:
    """Compute exact full-game gains with integer sums and local lock mixtures."""
    validate_profile(mode, profile)
    weights = prior_weights(prior)
    rows = mode.rows
    signals = mode.signals
    second_scale, second = common_denominator(profile.second)
    lock_products = [
        (row.route_lock.denominator if row.route_lock is not None else 1)
        * (lock.denominator if lock is not None else 1)
        for row in rows for lock in row.label_locks
    ]
    first_scale = lcm(*lock_products, *(p.denominator for flow in profile.first for p in flow))
    value = 0
    maxima = [0, 0]
    gradient = [0] * (2 * signals)
    for row_index, (row, flow) in enumerate(zip(rows, profile.first, strict=True)):
        group = row_index // mode.per_setup
        weight = weights[group]
        branches = []
        for route, (a, b) in enumerate(row.branches):
            start = signals * route
            m0, m1 = (
                weight * p.numerator * (first_scale // p.denominator) for p in flow[2 * route : 2 * route + 2]
            )
            va, vb = a.offset * second_scale, b.offset * second_scale
            for signal, (x, y) in enumerate(zip(a.slopes, b.slopes, strict=True)):
                q = second[start + signal]
                va += x * q
                vb += y * q
                gradient[start + signal] += m0 * x + m1 * y
            value += m0 * va + m1 * vb
            branches.append(mixed_integer(first_scale * va, first_scale * vb, row.label_locks[route]))
        maxima[group] += mixed_integer(*branches, row.route_lock)

    best_first = sum(weight * maximum for weight, maximum in zip(weights, maxima, strict=True))
    gain_second = sum(
        slope * (q if slope >= 0 else q - second_scale)
        for q, slope, lock in zip(second, gradient, mode.second_locks, strict=True)
        if lock is None
    )
    scale = first_scale * second_scale * mode.per_setup
    return Audit(
        Fraction(best_first - value, scale * PRIOR_TICKS),
        Fraction(gain_second, scale * PRIOR_TICKS),
        tuple(Fraction(maximum, scale) for maximum in maxima),
    )


def extremes(lock, reached=True):
    if lock is not None:
        return (lock,)
    return (ZERO, ONE) if reached else (ZERO,)


def allowed_flows(row: Type) -> tuple[Flow, ...]:
    choices = []
    for r in extremes(row.route_lock):
        for a, b in product(extremes(row.label_locks[0], r < ONE), extremes(row.label_locks[1], r > ZERO)):
            choices.append(((ONE - r) * (ONE - a), (ONE - r) * a, r * (ONE - b), r * b))
    return tuple(choices)


@dataclass(frozen=True, slots=True)
class Option:
    flow: Flow
    payoff: Form


def compile_options(mode: Mode) -> tuple[int, tuple[tuple[Option, ...], ...]]:
    flows = [allowed_flows(row) for row in mode.rows]
    scale = lcm(*(p.denominator for collection in flows for flow in collection for p in flow))
    result = []
    for row, choices in zip(mode.rows, flows, strict=True):
        options = []
        for flow in choices:
            mass = [value.numerator * (scale // value.denominator) for value in flow]
            constant = 0
            slopes = []
            for route, (a, b) in enumerate(row.branches):
                m0, m1 = mass[2 * route : 2 * route + 2]
                constant += m0 * a.offset + m1 * b.offset
                slopes.extend(m0 * x + m1 * y for x, y in zip(a.slopes, b.slopes, strict=True))
            options.append(Option(flow, Form(constant, tuple(slopes))))
        result.append(tuple(options))
    return scale, tuple(result)


@dataclass(frozen=True, slots=True)
class Equilibrium:
    prior: int
    profile: Profile
    mixtures: tuple[tuple[Fraction, ...], ...]
    verified: Audit

    @property
    def value(self) -> Fraction:
        return sum(w * value for w, value in zip(prior_weights(self.prior), self.verified.setup_values)) / PRIOR_TICKS


class Oracle:
    def __init__(self, mode: Mode, auditor=audit):
        self.mode = mode
        self.dimension = len(mode.second_locks)
        self.scale, self.options = compile_options(mode)
        self.auditor = auditor
        self.attempts = 0
        self.cost = np.zeros((2, self.dimension + len(self.options)))
        self.bounds = [
            (0, 1) if lock is None else (float(lock), float(lock)) for lock in mode.second_locks
        ] + [(None, None)] * len(self.options)
        self.offsets = []
        limits = []
        row_ids, col_ids, entries = [], [], []
        for index, options in enumerate(self.options):
            self.offsets.append(len(limits))
            group = index // mode.per_setup
            slack = self.dimension + index
            self.cost[group, slack] = 1
            for option in options:
                row = len(limits)
                limits.append(-option.payoff.offset / self.scale)
                for j, slope in enumerate(option.payoff.slopes):
                    if slope:
                        row_ids.append(row)
                        col_ids.append(j)
                        entries.append(slope / self.scale)
                row_ids.append(row)
                col_ids.append(slack)
                entries.append(-1)
        self.matrix = csr_matrix((entries, (row_ids, col_ids)), shape=(len(limits), self.cost.shape[1]))
        self.limits = np.array(limits)
        self.planes = self.matrix[:, : self.dimension].toarray()

    def _second(self, result, tolerance):
        proposal = result.x[: self.dimension]
        equations = []
        for j, lock in enumerate(self.mode.second_locks):
            if lock is not None or min(abs(proposal[j]), abs(proposal[j] - 1)) <= tolerance:
                coefficients = [0] * self.dimension
                coefficients[j] = 1
                equations.append((coefficients, round(proposal[j]) if lock is None else lock))
        positions = self.planes @ proposal - self.limits
        for row, options in enumerate(self.options):
            start = self.offsets[row]
            values = positions[start : start + len(options)]
            best = int(np.argmax(values))
            for pos, option in enumerate(options):
                if pos != best and values[best] - values[pos] <= tolerance:
                    delta = option.payoff - options[best].payoff
                    if any(delta.slopes):
                        equations.append((delta.slopes, -delta.offset))
        return reconstruct(equations, proposal)

    def _first(self, result, prior, q, tolerance):
        weights = prior_weights(prior)
        choices = []
        moving = []
        gradient = [0] * self.dimension
        for row, options in enumerate(self.options):
            weight = weights[row // self.mode.per_setup]
            values = [option.payoff.at(q) for option in options]
            best = max(values)
            eligible = [i for i, value in enumerate(values) if value == best]
            start = self.offsets[row]
            estimates = [
                -result.ineqlin.marginals[start + i] * PRIOR_TICKS / weight if weight else 0
                for i in eligible
            ]
            pivot = int(np.argmax(estimates))
            base_index = eligible[pivot]
            base = options[base_index].payoff
            choices.append(base_index)
            for j, slope in enumerate(base.slopes):
                gradient[j] += weight * slope
            for i, estimate in zip(eligible, estimates, strict=True):
                if i != base_index and estimate > tolerance:
                    delta = options[i].payoff - base
                    moving.append((row, i, estimate, tuple(weight * c for c in delta.slopes)))
        mixtures = [[ZERO] * len(options) for options in self.options]
        for i, base in enumerate(choices):
            mixtures[i][base] = ONE
        if moving:
            guesses = [entry[2] for entry in moving]
            equations = []
            for j, (probability, lock) in enumerate(zip(q, self.mode.second_locks, strict=True)):
                if lock is not None:
                    continue
                coeffs = [entry[3][j] for entry in moving]
                g = gradient[j] + sum(c * guess for c, guess in zip(coeffs, guesses, strict=True))
                scale = max(1, abs(gradient[j]) + sum(abs(c) for c in coeffs))
                if ZERO < probability < ONE or abs(g) <= tolerance * scale:
                    equations.append((coeffs, -gradient[j]))
            exact = reconstruct(equations, guesses)
            for (row, option, _, _), probability in zip(moving, exact, strict=True):
                mixtures[row][choices[row]] -= probability
                mixtures[row][option] = probability
        if any(not is_probability(p) for row in mixtures for p in row):
            raise CertificateError("infeasible first-player option mixture")
        return tuple(tuple(mix) for mix in mixtures)

    def realize(self, mixtures, q) -> Profile:
        flows = tuple(
            tuple(sum(p * option.flow[j] for p, option in zip(mix, options, strict=True)) for j in range(4))
            for mix, options in zip(mixtures, self.options, strict=True)
        )
        return Profile(flows, q)

    def solve(self, prior: int) -> Equilibrium:
        weights = prior_weights(prior)
        objective = (weights[0] * self.cost[0] + weights[1] * self.cost[1]) / PRIOR_TICKS
        last = None
        for method, tolerance in (("highs-ds", 2e-8), ("highs-ipm", 2e-9)):
            self.attempts += 1
            result = linprog(
                objective,
                A_ub=self.matrix,
                b_ub=self.limits,
                bounds=self.bounds,
                method=method,
                options={"primal_feasibility_tolerance": 1e-9, "dual_feasibility_tolerance": 1e-9},
            )
            try:
                if not result.success:
                    raise CertificateError(result.message)
                q = self._second(result, tolerance)
                mixtures = self._first(result, prior, q, tolerance)
                profile = self.realize(mixtures, q)
                verified = self.auditor(self.mode, prior, profile)
                if verified.first_gain or verified.second_gain:
                    raise CertificateError(
                        f"nonzero exact deviation gains {verified.first_gain}, {verified.second_gain}"
                    )
                return Equilibrium(prior, profile, mixtures, verified)
            except CertificateError as error:
                last = error
        raise CertificateError(f"could not certify prior {prior}: {last}") from last


def signaling_example() -> tuple[Mode, Profile]:
    red = (Form(0, (2,)), Form(0, (2,)))
    blue = (Form(2, (-2,)), Form(2, (-2,)))
    mode = Mode(((Type((red, red)),), (Type((blue, blue)),)), (None, None))
    shown = Profile(((ONE, ZERO, ZERO, ZERO), (ZERO, ZERO, ONE, ZERO)), (ZERO, ONE))
    return mode, shown


def check() -> tuple[int, int]:
    mode, shown = signaling_example()
    prior = PRIOR_TICKS // 2
    restricted = Mode(
        ((replace(mode.groups[0][0], route_lock=ZERO),), (replace(mode.groups[1][0], route_lock=ONE),)),
        mode.second_locks,
    )
    causal = audit(mode, prior, shown)
    conditional = audit(restricted, prior, shown)
    if causal.first_gain != 2 or causal.second_gain != 0 or conditional.exploitability != 0:
        raise AssertionError("signaling counterexample failed")
    if audit_integers(mode, prior, shown) != causal or audit_integers(restricted, prior, shown) != conditional:
        raise AssertionError("integer check missed a full-game deviation")
    example = Oracle(mode)
    if example.solve(prior).value != 1:
        raise AssertionError("wrong equilibrium value in the signaling example")
    count, attempts = 1, example.attempts
    for signals in (1, 2, 4, 8):
        for seed in (183, 450, 789):
            for locked in (False, True):
                oracle = Oracle(make_mode(signals, 8, seed, locked))
                for p in (0, 1, 515, 2048, 3170, 4095, 4096):
                    solved = oracle.solve(p)
                    if audit_integers(oracle.mode, p, solved.profile) != solved.verified:
                        raise AssertionError("integer and fractional checks disagree")
                    count += 1
                attempts += oracle.attempts
    return count, attempts


def random_profile(mode: Mode, rng: Random) -> Profile:
    def pick(lock, denominator):
        return lock if lock is not None else Fraction(rng.randrange(denominator + 1), denominator)

    first = []
    for row in mode.rows:
        r = pick(row.route_lock, 17)
        a = pick(row.label_locks[0], 19)
        b = pick(row.label_locks[1], 23)
        first.append(((ONE - r) * (ONE - a), (ONE - r) * a, r * (ONE - b), r * b))
    second = tuple(pick(lock, 29) for lock in mode.second_locks)
    return Profile(tuple(first), second)


def audit_benchmark(queries: int):
    print("signals_per_route,types_per_setup,kind,queries,fraction_us,integer_us,nonzero_profiles", flush=True)
    for signals, types in ((2, 16), (8, 16), (8, 32)):
        mode = make_mode(signals, types, 71 + signals, True)
        rng = Random(19)
        priors = [rng.randrange(PRIOR_TICKS + 1) for _ in range(queries)]
        oracle = Oracle(mode, auditor=audit_integers)
        solved = [oracle.solve(p).profile for p in priors]
        mixed = [random_profile(mode, rng) for _ in priors]
        for kind, profiles in (("equilibrium", solved), ("mixed", mixed)):
            samples = list(zip(priors, profiles, strict=True))
            start = perf_counter_ns()
            slow = [audit(mode, p, profile) for p, profile in samples]
            fractional = perf_counter_ns()
            fast = [audit_integers(mode, p, profile) for p, profile in samples]
            integer = perf_counter_ns()
            if slow != fast:
                raise AssertionError("different full-game audit results")
            print(
                f"{signals},{types},{kind},{queries},"
                f"{(fractional - start) / (1000 * queries):.6f},"
                f"{(integer - fractional) / (1000 * queries):.6f},"
                f"{sum(1 for sample in fast if sample.exploitability)}",
                flush=True,
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("solve", "check", "counterexample", "audit-bench"))
    parser.add_argument("--signals", type=int, default=4)
    parser.add_argument("--types", type=int, default=8, help="types per setup")
    parser.add_argument("--seed", type=int, default=183)
    parser.add_argument("--prior", type=int, default=2048)
    parser.add_argument("--locked", action="store_true")
    parser.add_argument("--queries", type=int, default=32)
    args = parser.parse_args()
    if min(args.signals, args.types, args.queries) < 1:
        parser.error("signals, types, and queries must be positive")
    if args.command == "counterexample":
        game, shown = signaling_example()
        result = audit(game, PRIOR_TICKS // 2, shown)
        print(f"Full-game exploitability {result.exploitability} fictional point")
        print(f"First player can gain {result.first_gain} by taking the other public route.")
    elif args.command == "check":
        count, attempts = check()
        print(f"Audited {count} two-stage equilibria in {attempts} optimizer attempts.")
        print("Fixed-route conditional audit was zero on the two-point full-game deviation.")
    elif args.command == "audit-bench":
        audit_benchmark(args.queries)
    else:
        mode = make_mode(args.signals, args.types, args.seed, args.locked)
        solved = Oracle(mode).solve(args.prior)
        print(f"First-player value {solved.value} fictional points")
        print("Second-player label probabilities", " ".join(str(q) for q in solved.profile.second))
        print(f"Exact full-game exploitability {solved.verified.exploitability} points")


if __name__ == "__main__":
    main()
