# Signal Switch with more private signals

## Question and scope

The [two-signal experiments](two-private-signals.md) enumerated intersections of lines. Explicit arrangement enumeration can have $\Theta(N^d)$ vertices for $N$ payoff hyperplanes in dimension $d$ at fixed $d$. This experiment tests a different way to find exact equilibria as the number of second-player private signals grows. Signal Switch is an offline, simultaneous-label game with fictional points.

## Exact reference

There are two hidden setups with a locked prior $p$ and $1-p$. In each setup the first player sees one of $S$ equally likely private types. The second player sees one of $d$ equally likely private signals. Both choose one of two labels. If the second player uses label-1 probabilities $q_1,\ldots,q_d$, a first-player label with score parameters $c,a$ gives expected payoff $c+a^\top q$. Such a form can be realized by awarding $c+d a_j$ when signal $j$ occurs and label 1 is selected, and $c$ otherwise. The second player gets the negative of the first-player points. Either player's decisions can be locked to rational mixtures.

For each free first-player type, put an epigraph variable above both of its affine label payoffs. A locked type contributes one affine mixed payoff. Minimize the sum weighted by setup and type probability over the second player's feasible box. The LP has $d+F$ variables and $2F$ inequalities for $F$ free types, plus simple bounds. Construction stores $O(F(d+1))$ coefficients. [estimate+math]

HiGHS proposes $q$ and supplies dual values for the free-type label inequalities. After dividing the inequality multipliers by the type's reach, they give candidate label probabilities. Use exact rational row reduction on the approximately active bounds and ties to reconstruct $q$. Use the tight gradient conditions to reconstruct the first player's fractional tie probabilities. On each free second-player coordinate, the payoff gradient must be zero in the interior, nonnegative at 0, or nonpositive at 1. A fixed coordinate has no gradient sign condition. [SciPy HiGHS dual simplex documentation](https://docs.scipy.org/doc/scipy/reference/optimize.linprog-highs-ds.html)

The independent audit computes the shown payoff, maximizes at each free first-player type, and minimizes the shown affine payoff at every free second-player coordinate. Locked choices stay fixed in both deviations. All comparisons and gains in the audit use rational arithmetic. Two zero gains prove equilibrium for the displayed strategies. The optimizer is a proposal mechanism. A failed certificate triggers one retry with the interior-point method, and a second failure is reported as an error. The method's ability to reconstruct a solution on arbitrary ill-conditioned inputs remains an empirical question. [SciPy HiGHS interior-point documentation](https://docs.scipy.org/doc/scipy/reference/optimize.linprog-highs-ipm.html)

## Prepare intervals without enumerating vertices

For a fixed second-player policy $q$, the maximum payoff of the first player is $\ell_q(p)=(1-p)F_0(q)+pF_1(q)$. The game value is the lower envelope $V(p)=\min_q\ell_q(p)$. At two solved endpoints, each minimizing policy supplies an affine upper bound on $V$. If one policy is optimal at both endpoints, concavity of $V$ gives equality throughout the interval.

When the endpoint policies differ, choose an interior grid tick near the intersection of their upper bounds and solve there. Split into two intervals and repeat. If the new value equals an existing bound, use that existing minimizing policy at the new endpoint. If two endpoints are adjacent, their two exact solutions cover the remaining ticks. Every branch shrinks its interval, and each tick needs at most one optimizer solve. Midpoint search uses the same certificate with a different choice of interior tick. Searching at weighted-sum intersections has established prior art. [Aneja and Nair, 1979](https://doi.org/10.1287/mnsc.25.1.73)

The compiled interval certifies both players. At an endpoint any maximizing equilibrium policy pairs with any minimizing equilibrium policy. For an interval where $q$ is optimal throughout, interpolate the two certified first-player policies in **realization mass**. A row in setup $z$ has mass $w_z(p)\alpha_i(p)$ for label 1, where $w_z$ is the setup weight and $\alpha_i$ is the behavior probability. Both the mass bounds and the locked-mix equalities are linear in $p$. Support remains on best first-player labels against the fixed $q$. The second player's gradient conditions are linear in these masses and stay feasible under interpolation. This proves zero exploitability at any tick in a certified interval. The lookup can return that certificate immediately or materialize all probabilities for the independent audit. [estimate+math]

## Run

The environment used Python 3.12.14, NumPy 2.3.5 and SciPy 1.17.0. The checks cover 253 certified equilibria in 253 optimizer attempts, plus two deliberately poor policies with known nonzero gains. They use 1–16 signals, endpoint priors, mixed locks, nearly parallel payoff hyperplanes, and coincident ties. [measured@AMD EPYC 9V74, 1 vCPU]

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 proto/signal_switch_oracle.py check
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 proto/signal_switch_oracle.py solve --signals 16 --types 32 --locked --shape near-parallel --prior 3751
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 proto/signal_switch_intervals.py check
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 proto/signal_switch_intervals.py query --signals 8 --prior 2021 --locked
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 taskset -c 1 python3 proto/signal_switch_intervals.py bench --trials 3 --queries 32
```

## Prepared schedule measurements

One pinned Linux x86-64 EPYC 9V74 vCPU. Each row aggregates three seeded single-mode games with 16 types per setup. Method order alternates. The direct baseline reuses its LP matrix and solves one listed prior at a time. Preparation includes the optimizer setup and all exact certificates. The prepared-profile check audited 4,427 profiles, including all 4,097 ticks of a constant fixture. The benchmark audited 576 queries per preparation method and checked their values against fresh solves. The two preparation methods took 5,070 optimizer calls total, with no retries observed. [measured@AMD EPYC 9V74, 1 vCPU]

| Signals | Payoff family | Direct query, ms | Crossing calls | Midpoint calls | Crossing build, ms | Midpoint build, ms |
|---:|---|---:|---:|---:|---:|---:|
| 2 | Clustered | 2.95 | 37 | 105 | 112 | 318 |
| 4 | Clustered | 3.82 | 79 | 194 | 307 | 727 |
| 8 | Clustered | 5.75 | 99 | 228 | 609 | 1,403 |
| 16 | Clustered | 13.61 | 110 | 252 | 1,527 | 3,733 |
| 8 | Nearly parallel with locks | 5.26 | 83 | 198 | 438 | 1,070 |
| 16 | Coincident with locks | 12.75 | 91 | 227 | 1,239 | 2,921 |

The largest observed crossing build was 1,936 ms for one synthetic mode. For 16 clustered signals the median crossing schedule had 38 intervals. Lookup took 2.40 µs, materializing both policies took another 74.5 µs, and the independent full audit took another 3.77 ms. These measurements show an amortization benefit across repeated edits. A single prior is cheaper to solve directly. The raw data are in [many-signal-schedule.csv](many-signal-schedule.csv). [measured@AMD EPYC 9V74, 1 vCPU]

## Faster exact audit

Take one common denominator $D_A$ for the first player's probabilities and another $D_B$ for the second player's. With these scales each type's displayed payoff and best response can be accumulated with integer products and sums. The second player's gain on an unlocked coordinate is $g_jQ_j$ for a nonnegative gradient numerator $g_j$ or $g_j(Q_j-D_B)$ for a negative one, where $Q_j$ is the displayed probability numerator. Divide the summed gains by $4096 S D_A D_B$. The two audits agree exactly for rational profiles. Integer cost depends on the bit lengths of the common denominators. [estimate+math]

Four runs used 64 queries per workload and included equilibrium profiles and deliberately chosen mixed profiles with locks. Both audits agreed on all 2,048 profiles, including 1,024 nonzero gaps. Each table entry is the median of four batch averages in microseconds. Raw data are in [many-signal-audit.csv](many-signal-audit.csv). [measured@AMD EPYC 9V74, 1 vCPU]

| Signals | Types per setup | Profiles | Fraction audit, µs | Integer audit, µs |
|---:|---:|---|---:|---:|
| 2 | 16 | Equilibrium | 722 | 75 |
| 8 | 16 | Equilibrium | 1,789 | 118 |
| 16 | 16 | Equilibrium | 3,164 | 171 |
| 16 | 64 | Mixed | 13,316 | 640 |

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 taskset -c 1 python3 proto/signal_switch_oracle.py audit-bench --queries 64
```

## Solve on demand and certify nearby priors

For a certified solution at tick $p_*$, keep the second player's policy and all first-player pure and locked behaviors fixed. A free type with a fractional choice is tied against that second-player policy. Its label-1 realization mass can move as $x_i(p)=x_i(p_*)+d_i(p-p_*)$. At zero setup reach its behavior can be arbitrary among its tied labels.

The derivative of the second player's payoff gradient is a fixed contribution from the frozen rows plus a linear combination of the $d_i$. Solve for $d_i$ by keeping each free interior gradient zero. The implementation also tries to preserve zero gradients on tight boundaries. It can fall back to the interior equations or the single verified anchor if this choice of moving rows cannot extend. This uses the same principle as active-set analysis in parametric LP. [Gal and Nedoma, 1972](https://doi.org/10.1287/mnsc.18.7.406)

Intersect the inequalities $0\le x_i(p)\le w_z(p)$ with the required gradient signs. Every inequality is affine in $p$. Round each lower bound up and upper bound down to a grid tick, preserving equality. Any tick in the resulting interval has a feasible first-player policy. All its free rows maximize against the fixed second-player policy and the gradient conditions certify the second player's best response. The interval is exact for the chosen affine masses. Other tied-row choices can give a wider interval. [estimate+math]

`OnlineSolver` uses a table of 4,097 references to these certificates for one mode. A miss calls the exact reference once and fills the ticks it can certify. A hit reads the certificate and reconstructs the moving rows. The command-line tool runs the integer audit on every displayed strategy. Changing a lock creates a new mode and a new cache.

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 proto/signal_switch_online.py check
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 proto/signal_switch_online.py query --signals 4 --types 4 --lock-first 2 1/3 --lock-second 1 1/4 --prior 2021 --prior 2022
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 taskset -c 1 python3 proto/signal_switch_online.py bench --trials 3 --queries 48
```

The query example fixes first-player row 2 and second-player signal 1. Indices start at zero. It solves both requested priors with one optimizer call and certifies ticks 1,242–2,377 for that configuration. The standalone check audited 4,233 profiles with the fractional reference. [measured@AMD EPYC 9V74, 1 vCPU]

### On-demand measurements

The direct and on-demand methods both use the integer audit. Timing starts inside an already loaded Python process and includes LP setup, the requested solve, and certification. Each row shows the median of three seeded traces of 48 queries for one mode with 16 types per setup. Near traces stay within 64 ticks of the center. Sweep traces span all priors in order. Random traces sample the whole grid. The baseline re-solves each requested prior. All 2,160 compared profiles had zero exact gains and agreed with the direct value. Raw data are in [many-signal-online.csv](many-signal-online.csv). [measured@AMD EPYC 9V74, 1 vCPU]

| Signals | Payoff family | Edits | Direct total, ms | On-demand total, ms | On-demand solves out of 48 |
|---:|---|---|---:|---:|---:|
| 2 | Clustered | Near | 117.09 | 7.29 | 1 |
| 8 | Clustered | Near | 220.05 | 20.90 | 2 |
| 16 | Clustered | Near | 568.77 | 45.92 | 2 |
| 16 | Clustered | Sweep | 496.10 | 350.89 | 25 |
| 16 | Clustered | Random | 521.19 | 264.50 | 18 |
| 16 | Coincident with locks | Near | 453.23 | 27.57 | 1 |

For clustered 16-signal near traces, the first verified result took 16.01 ms with the cache and 12.00 ms with a direct solve. A cache hit took a median 295 µs including the exact audit. The largest observed time to the first on-demand result was 18.70 ms across all traces. This trades first-query work for reuse on later edits. Robust numerical reconstruction and multi-stage play remain open beyond the tested single-mode game. [measured@AMD EPYC 9V74, 1 vCPU]

## Pick up here

Use the direct oracle for isolated queries and the on-demand solver for repeated edits of the locked root mixture. Start the next generalization with a small two-stage fictional game where an earlier public choice affects the distribution of private types at the next decision. Establish an independent full-game best-response check before testing any reuse across stages. The current proof uses a single simultaneous decision by each player after their private observations.
