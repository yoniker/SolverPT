"""Linear optimization with exact certificates for an offline points game."""

import argparse
from dataclasses import dataclass
from fractions import Fraction
from random import Random

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import csr_matrix


PRIOR_TICKS = 4096
ZERO = Fraction(0)
ONE = Fraction(1)
SHAPES = ("clustered", "near-parallel", "coincident")


class CertificateError(RuntimeError):
    """An optimizer proposal could not be certified."""


@dataclass(frozen=True, slots=True)
class Form:
    offset: int
    slopes: tuple[int, ...]

    def at(self, probabilities: tuple[Fraction, ...]) -> Fraction:
        return self.offset + sum(
            gain * probability
            for gain, probability in zip(self.slopes, probabilities, strict=True)
            if gain
        )

    def __sub__(self, other: "Form") -> "Form":
        return Form(
            self.offset - other.offset,
            tuple(a - b for a, b in zip(self.slopes, other.slopes, strict=True)),
        )


@dataclass(frozen=True, slots=True)
class Row:
    labels: tuple[Form, Form]
    lock: Fraction | None = None


@dataclass(frozen=True, slots=True)
class Mode:
    groups: tuple[tuple[Row, ...], tuple[Row, ...]]
    second_locks: tuple[Fraction | None, ...]

    def __post_init__(self):
        if len(self.groups) != 2 or not self.groups[0] or len(self.groups[0]) != len(self.groups[1]):
            raise ValueError("the two setups must have the same positive number of rows")
        if not self.second_locks:
            raise ValueError("the second player must have at least one signal")
        for row in self.rows:
            if len(row.labels) != 2 or any(len(a.slopes) != len(self.second_locks) for a in row.labels):
                raise ValueError("each row needs two labels with a slope for every signal")
            if any(not isinstance(value, int) for a in row.labels for value in (a.offset, *a.slopes)):
                raise ValueError("payoff coefficients must be integers")
        locks = (*self.second_locks, *(row.lock for row in self.rows))
        if any(
            lock is not None and (not isinstance(lock, (int, Fraction)) or not ZERO <= lock <= ONE)
            for lock in locks
        ):
            raise ValueError("lock probabilities must be rationals between zero and one")

    @property
    def rows(self) -> tuple[Row, ...]:
        return self.groups[0] + self.groups[1]

    @property
    def per_setup(self) -> int:
        return len(self.groups[0])


def prior_weights(prior: int) -> tuple[int, int]:
    if not isinstance(prior, int) or not 0 <= prior <= PRIOR_TICKS:
        raise ValueError("prior tick is outside the supported range")
    return PRIOR_TICKS - prior, prior


def make_mode(signals: int, per_setup: int, seed: int, shape: str, locked: bool) -> Mode:
    if shape not in SHAPES:
        raise ValueError("unknown payoff shape")
    rng = Random(seed)
    groups = []
    for setup in range(2):
        group = []
        for index in range(per_setup):
            if shape == "near-parallel":
                sign = rng.choice((-1, 1))
                delta = tuple(sign * (18 + rng.randrange(-2, 3)) for _ in range(signals))
            elif shape == "coincident":
                delta = tuple(2 * rng.randrange(-4, 5) for _ in range(signals))
            else:
                delta = tuple(rng.randrange(-8, 9) for _ in range(signals))
            if shape == "coincident":
                offset = -(sum(delta) // 2)
            else:
                center = 1 if setup == 0 else 3
                offset = -round(sum(delta) * center / 4) + rng.randrange(-2, 3)
            middle = tuple(rng.randrange(-1, 2) for _ in range(signals))
            shift = rng.randrange(-2, 3)
            labels = tuple(
                Form(shift + sign * offset, tuple(a + sign * b for a, b in zip(middle, delta)))
                for sign in (-1, 1)
            )
            lock = Fraction(rng.randrange(1, 64), 64) if locked and (index + setup) % 7 == 0 else None
            group.append(Row(labels, lock))
        groups.append(tuple(group))
    second_locks = [None] * signals
    if locked:
        second_locks[seed % signals] = Fraction(rng.randrange(1, 64), 64)
    return Mode(tuple(groups), tuple(second_locks))


@dataclass(frozen=True, slots=True)
class Profile:
    first: tuple[Fraction, ...]
    second: tuple[Fraction, ...]


@dataclass(frozen=True, slots=True)
class Audit:
    first_gain: Fraction
    second_gain: Fraction
    setup_values: tuple[Fraction, Fraction]

    @property
    def exploitability(self) -> Fraction:
        return (self.first_gain + self.second_gain) / 2


def audit(mode: Mode, prior: int, profile: Profile) -> Audit:
    """Evaluate both allowed pure best responses using the displayed probabilities."""
    weights = prior_weights(prior)
    if len(profile.first) != 2 * mode.per_setup or len(profile.second) != len(mode.second_locks):
        raise CertificateError("invalid profile shape")
    if any(not isinstance(p, (int, Fraction)) or not ZERO <= p <= ONE for p in (*profile.first, *profile.second)):
        raise CertificateError("profile probabilities must be rationals between zero and one")
    if any(lock is not None and lock != p for lock, p in zip(mode.second_locks, profile.second)):
        raise CertificateError("second-player lock violation")

    # Accumulate the played affine payoff and the maximizing player's raw best response.
    constant = ZERO
    gradient = [ZERO] * len(profile.second)
    maxima = [ZERO, ZERO]
    for index, (row, mix) in enumerate(zip(mode.rows, profile.first, strict=True)):
        if row.lock is not None and row.lock != mix:
            raise CertificateError("first-player lock violation")
        group = index // mode.per_setup
        w = weights[group]
        first, second = row.labels
        if row.lock is None:
            maxima[group] += max(first.at(profile.second), second.at(profile.second))
        else:
            maxima[group] += (1 - mix) * first.at(profile.second) + mix * second.at(profile.second)
        if w == 0:
            continue
        a_reach, b_reach = w * (1 - mix), w * mix
        constant += first.offset * a_reach + second.offset * b_reach
        for j, (a, b) in enumerate(zip(first.slopes, second.slopes, strict=True)):
            gradient[j] += a * a_reach + b * b_reach

    shown = constant + sum(p * slope for p, slope in zip(profile.second, gradient))
    best_first = sum(w * maximum for w, maximum in zip(weights, maxima))
    best_second = constant + sum(
        (p * slope if lock is not None else min(ZERO, slope))
        for p, lock, slope in zip(profile.second, mode.second_locks, gradient)
    )
    scale = PRIOR_TICKS * mode.per_setup
    return Audit(
        (best_first - shown) / scale,
        (shown - best_second) / scale,
        tuple(value / mode.per_setup for value in maxima),
    )


def reconstruct(equations, proposal) -> tuple[Fraction, ...]:
    """Solve the selected equalities exactly, completing free coordinates from the proposal."""
    rows = [[Fraction(v) for v in coefficients] + [Fraction(rhs)] for coefficients, rhs in equations]
    size = len(proposal)
    pivots = []
    for col in range(size):
        rank = len(pivots)
        chosen = next((i for i in range(rank, len(rows)) if rows[i][col]), None)
        if chosen is None:
            continue
        rows[rank], rows[chosen] = rows[chosen], rows[rank]
        divisor = rows[rank][col]
        rows[rank] = [value / divisor for value in rows[rank]]
        for below in range(rank + 1, len(rows)):
            factor = rows[below][col]
            if factor:
                rows[below] = [
                    value - factor * pivot for value, pivot in zip(rows[below], rows[rank])
                ]
        pivots.append(col)
    if any(row[-1] != 0 for row in rows[len(pivots) :]):
        raise CertificateError("selected equalities are inconsistent")
    solved = [Fraction(float(value)).limit_denominator(1_000_000) for value in proposal]
    for row, col in reversed(list(enumerate(pivots))):
        solved[col] = rows[row][-1] - sum(
            rows[row][j] * solved[j] for j in range(col + 1, size) if rows[row][j]
        )
    return tuple(solved)


@dataclass(frozen=True, slots=True)
class Equilibrium:
    prior: int
    profile: Profile
    setup_values: tuple[Fraction, Fraction]

    def value_at(self, prior: int) -> Fraction:
        return sum(w * f for w, f in zip(prior_weights(prior), self.setup_values)) / PRIOR_TICKS


class Oracle:
    """Use HiGHS to propose strategies. Accept them only after an exact audit."""

    def __init__(self, mode: Mode):
        self.mode = mode
        self.rows = mode.rows
        self.deltas = tuple(row.labels[1] - row.labels[0] for row in self.rows)
        self.signals = len(mode.second_locks)
        self.free = tuple(i for i, row in enumerate(self.rows) if row.lock is None)
        self.cost = np.zeros((2, self.signals + len(self.free)))
        limits = np.zeros(2 * len(self.free))
        row_ids = []
        column_ids = []
        coefficients = []
        for i, index in enumerate(self.free):
            self.cost[index // mode.per_setup, self.signals + i] = 1
            for label, form in enumerate(self.rows[index].labels):
                row = 2 * i + label
                limits[row] = -form.offset
                for column, coefficient in enumerate(form.slopes):
                    if coefficient:
                        row_ids.append(row)
                        column_ids.append(column)
                        coefficients.append(coefficient)
                row_ids.append(row)
                column_ids.append(self.signals + i)
                coefficients.append(-1)
        for i, row in enumerate(self.rows):
            if row.lock is not None:
                self.cost[i // mode.per_setup, : self.signals] += [
                    a + float(row.lock) * delta for a, delta in zip(row.labels[0].slopes, self.deltas[i].slopes)
                ]
        self.constraint_matrix = (
            csr_matrix((coefficients, (row_ids, column_ids)), shape=(len(limits), self.cost.shape[1]))
            if len(limits) else None
        )
        self.limits = limits if len(limits) else None
        self.bounds = [
            (0, 1) if lock is None else (float(lock), float(lock)) for lock in mode.second_locks
        ] + [(None, None)] * len(self.free)
        self.attempts = 0

    def _second(self, result, tolerance: float) -> tuple[Fraction, ...]:
        proposal = result.x[: self.signals]
        equations = []
        for index, lock in enumerate(self.mode.second_locks):
            if lock is not None or min(abs(proposal[index]), abs(proposal[index] - 1)) <= tolerance:
                unit = [0] * self.signals
                unit[index] = 1
                equations.append((unit, lock if lock is not None else round(proposal[index])))
        for index in self.free:
            delta = self.deltas[index]
            if any(delta.slopes) and abs(delta.offset + np.dot(delta.slopes, proposal)) <= tolerance:
                equations.append((delta.slopes, -delta.offset))
        return reconstruct(equations, proposal)

    def _first(self, result, prior: int, q: tuple[Fraction, ...], tolerance: float) -> tuple[Fraction, ...]:
        weights = prior_weights(prior)
        approximations = [0.0] * len(self.rows)
        for i, index in enumerate(self.free):
            weight = weights[index // self.mode.per_setup]
            if weight:
                approximations[index] = -result.ineqlin.marginals[2 * i + 1] * PRIOR_TICKS / weight

        first = []
        fractional = []
        base = [ZERO] * self.signals
        for index, row in enumerate(self.rows):
            weight = weights[index // self.mode.per_setup]
            delta = self.deltas[index]
            at_q = delta.at(q)
            alpha = approximations[index]
            if row.lock is not None:
                mix = row.lock
            elif at_q > 0:
                mix = ONE
            elif at_q < 0 or weight == 0 or alpha <= tolerance:
                mix = ZERO
            elif alpha >= 1 - tolerance:
                mix = ONE
            else:
                mix = ZERO
                fractional.append(index)
            first.append(mix)
            if weight:
                for j, (a, change) in enumerate(zip(row.labels[0].slopes, delta.slopes)):
                    base[j] += weight * (a + mix * change)

        if fractional:
            estimates = [approximations[index] for index in fractional]
            equations = []
            for j, lock in enumerate(self.mode.second_locks):
                if lock is not None:
                    continue
                coefficients = [
                    weights[index // self.mode.per_setup] * self.deltas[index].slopes[j]
                    for index in fractional
                ]
                rough = float(base[j]) + sum(a * b for a, b in zip(coefficients, estimates))
                scale = max(1, abs(base[j]) + sum(abs(v) for v in coefficients))
                if ZERO < q[j] < ONE or abs(rough) <= tolerance * scale:
                    equations.append((coefficients, -base[j]))
            solved = reconstruct(equations, estimates)
            for index, probability in zip(fractional, solved, strict=True):
                first[index] = probability
        return tuple(first)

    def solve(self, prior: int) -> Equilibrium:
        weights = prior_weights(prior)
        objective = (weights[0] * self.cost[0] + weights[1] * self.cost[1]) / PRIOR_TICKS
        last = None
        for method, tolerance in (("highs-ds", 2e-8), ("highs-ipm", 2e-9)):
            self.attempts += 1
            result = linprog(
                objective,
                A_ub=self.constraint_matrix,
                b_ub=self.limits,
                bounds=self.bounds,
                method=method,
                options={"primal_feasibility_tolerance": 1e-9, "dual_feasibility_tolerance": 1e-9},
            )
            try:
                if not result.success:
                    raise CertificateError(result.message)
                q = self._second(result, tolerance)
                profile = Profile(self._first(result, prior, q, tolerance), q)
                verified = audit(self.mode, prior, profile)
                if verified.first_gain != 0 or verified.second_gain != 0:
                    raise CertificateError(
                        f"nonzero exact deviation gains {verified.first_gain}, {verified.second_gain}"
                    )
                return Equilibrium(prior, profile, verified.setup_values)
            except CertificateError as error:
                last = error
        raise CertificateError(f"could not certify prior {prior}: {last}") from last


def fixture() -> Mode:
    x = Row((Form(0, (10, 0)), Form(10, (-10, 0))))
    y = Row((Form(0, (0, 10)), Form(10, (0, -10))))
    return Mode(((x, y), (x, y)), (None, None))


def check_oracle() -> tuple[int, int]:
    game = fixture()
    low = audit(game, PRIOR_TICKS // 2, Profile((ZERO,) * 4, (ZERO, ZERO)))
    high = audit(game, PRIOR_TICKS // 2, Profile((ONE,) * 4, (ZERO, ZERO)))
    if (low.first_gain, low.second_gain, high.first_gain, high.second_gain) != (10, 0, 0, 10):
        raise AssertionError("known nonzero deviations failed")
    oracle = Oracle(game)
    optimum = oracle.solve(PRIOR_TICKS // 2)
    if optimum.profile.second != (Fraction(1, 2), Fraction(1, 2)) or optimum.value_at(optimum.prior) != 5:
        raise AssertionError("fixture equilibrium failed")
    count, attempts = 1, oracle.attempts
    for signals in (1, 2, 3, 4, 8, 12, 16):
        for shape in SHAPES:
            for locked in (False, True):
                oracle = Oracle(make_mode(signals, 12, 29 + signals, shape, locked))
                for prior in (0, 1, 117, 2048, 4095, 4096):
                    oracle.solve(prior)
                    count += 1
                attempts += oracle.attempts
    return count, attempts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("solve", "check"))
    parser.add_argument("--signals", type=int, default=4)
    parser.add_argument("--types", type=int, default=12, help="types per setup")
    parser.add_argument("--seed", type=int, default=29)
    parser.add_argument("--prior", type=int, default=2048, help="root probability in ticks out of 4096")
    parser.add_argument("--shape", choices=SHAPES, default="clustered")
    parser.add_argument("--locked", action="store_true")
    args = parser.parse_args()
    if args.signals < 1 or args.types < 1:
        parser.error("signals and types must be positive")
    if args.command == "check":
        count, attempts = check_oracle()
        print(f"Certified {count} equilibria in {attempts} optimizer attempts and checked two nonzero gains.")
        return
    oracle = Oracle(make_mode(args.signals, args.types, args.seed, args.shape, args.locked))
    equilibrium = oracle.solve(args.prior)
    print("Second-player probabilities:", " ".join(str(p) for p in equilibrium.profile.second))
    print(f"First-player value {equilibrium.value_at(args.prior)} fictional points")
    print("Exact mean exploitability 0 points")


if __name__ == "__main__":
    main()
