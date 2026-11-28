# Signal Routes with a public choice and private information

## Question

The [one-stage experiments](many-private-signals.md) held the distribution of private types fixed during the simultaneous decisions. Signal Routes lets the first player choose a public route based on their type. That choice can change the type distribution the second player faces. The game awards fictional points.

## Game

The first player sees a setup and a type. A root probability specifies the setup, and types within each setup are equally likely. The first player chooses route 0 or route 1. The second player sees the route and a private signal. Both then choose between two labels. The first player's payoff for one final label on route $r$ is $c+a^\top q_r$ in expectation against the second player's label probabilities $q_r$. Conditional on each signal, the terminal payoff can be set to realize that affine form. The second player's payoff is the negative of the first player's points.

The first player's route probability can be locked separately for each type. Both final-label distributions can also be locked. The second player has a separate lock for every route and signal. The code stores the first policy as four joint route-and-label probabilities. A final label lock fixes its action mass to the locked probability times that route's mass. When a route has zero mass, that equality is defined and its declared lock remains meaningful.

## Why checking each route separately can fail

Consider two equally likely types. Type R earns 2 when the second player uses label 1 and 0 otherwise. Type B has the reversed payoff. The first player's final label is irrelevant. The displayed first-player policy sends type R down route 0 and type B down route 1. The second player's best responses at the two reached routes use label 0 at route 0 and label 1 at route 1. The payoff is zero and the deviation check is zero if the two routes are forced.

In the full game, each type can take the other route. Each then earns 2 against the shown second-player policy. The first player's full-game gain is 2, the second player's gain is 0, and mean exploitability is 1 fictional point. A first-player strategy that uses the same route for both types and a second-player strategy that uses the same mix on both routes are an equilibrium with value 1. [estimate+math]

## Joint solve and independent check

A type with a free route has up to four extreme choices. It can choose a route and choose a final label there, or take the required conditional mix. A type with a fixed route mixture chooses among products of the two allowed conditional behaviors. Every feasible first-player realization flow is in the convex hull of these options. Given $q_0,q_1$, each option is one affine payoff, and the best response is the maximum over the options.

The sparse LP minimizes the weighted sum of the per-type maxima. There is a column for each second-player probability, one epigraph variable per first-player type, and one inequality per option. This has $O(Nd)$ stored coefficients for $N$ types and $d$ second-player signals per route. HiGHS proposes a policy. Exact equations from active inequalities recover the second-player probabilities and first-player option mixes. The solve is accepted only if both rational deviation gains are zero. An instance can fail reconstruction and raise an error. This is a specialized two-stage LP, related to the use of realization plans for perfect-recall games. [Koller, Megiddo, and von Stengel, 1996](https://ai.stanford.edu/~koller/Papers/Koller%2Bal%3AGEB96.pdf)

The audit calculates the raw shown payoff without using the option lists. For a first-player deviation it first maximizes over final labels subject to any label lock, and then over routes subject to any route lock. This includes routes with zero shown reach for that type. For a second-player deviation it holds the shown first-player route-and-label flows fixed. The payoff is then affine in each unlocked second-player probability, so the exact minimum chooses an endpoint for each coordinate. The two gains are divided by the same chance normalization and averaged. [estimate+math]

## Reproduce

Python 3.12.14 with NumPy 2.3.5 and SciPy 1.17.0. The reference certified 169 cases in 169 optimizer attempts, including priors 0 and 1, locks on both stages, and one to eight second-player signals per route. The counterexample and its restricted version match the hand calculation. [measured@AMD EPYC 9V74, 1 vCPU]

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 -B proto/signal_routes.py counterexample
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 -B proto/signal_routes.py check
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 -B proto/signal_routes.py solve --signals 8 --types 32 --prior 2081 --locked
```

## Faster full-game audit

Use common denominators for the displayed route-and-label flows and for the second player's probabilities. Include products of route-lock and label-lock denominators in the flow scale. This makes the nested lock mixtures exact integer divisions, even on a route with zero displayed reach. Compute each type's best response over both routes, accumulate the shown payoff and second-player slopes, then reduce the final gain fractions. The reference and integer versions agree for feasible rational profiles. Runtime depends in part on the bit length of the common denominators. [estimate+math]

Four runs each checked 32 equilibrium and 32 deliberately mixed profiles at three sizes with locks. Both auditors agreed exactly on all 768 profiles, including 384 nonzero gains. The entries are medians of four batch averages. Raw data are in [two-stage-audit.csv](two-stage-audit.csv). [measured@AMD EPYC 9V74, 1 vCPU]

| Signals per route | Types per setup | Profiles | Fraction audit, µs | Integer audit, µs |
|---:|---:|---|---:|---:|
| 2 | 16 | Equilibrium | 1,454 | 363 |
| 8 | 16 | Equilibrium | 4,042 | 497 |
| 8 | 32 | Equilibrium | 7,965 | 952 |
| 8 | 32 | Mixed | 7,154 | 959 |

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 taskset -c 1 python3 -B proto/signal_routes.py audit-bench --queries 32
```

## Pick up here

Test on-demand reuse by moving probability mass between equally good full route-and-label options. Verify the new route flows with the whole-game audit at every reported query.
