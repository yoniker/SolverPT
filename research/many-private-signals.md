# Signal Switch with more private signals

## Question and scope

The [two-signal experiments](two-private-signals.md) enumerated intersections of lines. Explicit arrangement enumeration can have $\Theta(N^d)$ vertices for $N$ payoff hyperplanes in dimension $d$ at fixed $d$. This experiment tests a different way to find exact equilibria as the number of second-player private signals grows. Signal Switch is an offline, simultaneous-label game with fictional points.

## Exact reference

There are two hidden setups with a locked prior $p$ and $1-p$. In each setup the first player sees one of $S$ equally likely private types. The second player sees one of $d$ equally likely private signals. Both choose one of two labels. If the second player uses label-1 probabilities $q_1,\ldots,q_d$, a first-player label with score parameters $c,a$ gives expected payoff $c+a^\top q$. Such a form can be realized by awarding $c+d a_j$ when signal $j$ occurs and label 1 is selected, and $c$ otherwise. The second player gets the negative of the first-player points. Either player's decisions can be locked to rational mixtures.

For each free first-player type, put an epigraph variable above both of its affine label payoffs. A locked type contributes one affine mixed payoff. Minimize the sum weighted by setup and type probability over the second player's feasible box. The LP has $d+F$ variables and $2F$ inequalities for $F$ free types, plus simple bounds. Construction stores $O(F(d+1))$ coefficients. [estimate+math]

HiGHS proposes $q$ and supplies dual values for the free-type label inequalities. After dividing the inequality multipliers by the type's reach, they give candidate label probabilities. Use exact rational row reduction on the approximately active bounds and ties to reconstruct $q$. Use the tight gradient conditions to reconstruct the first player's fractional tie probabilities. On each free second-player coordinate, the payoff gradient must be zero in the interior, nonnegative at 0, or nonpositive at 1. A fixed coordinate has no gradient sign condition. [SciPy HiGHS dual simplex documentation](https://docs.scipy.org/doc/scipy/reference/optimize.linprog-highs-ds.html)

The independent audit computes the shown payoff, maximizes at each free first-player type, and minimizes the shown affine payoff at every free second-player coordinate. Locked choices stay fixed in both deviations. All comparisons and gains in the audit use rational arithmetic. Two zero gains prove equilibrium for the displayed strategies. The optimizer is a proposal mechanism. A failed certificate triggers one retry with the interior-point method, and a second failure is reported as an error. The method's ability to reconstruct a solution on arbitrary ill-conditioned inputs remains an empirical question. [SciPy HiGHS interior-point documentation](https://docs.scipy.org/doc/scipy/reference/optimize.linprog-highs-ipm.html)

## Run

The environment used Python 3.12.14, NumPy 2.3.5 and SciPy 1.17.0. The checks cover 253 certified equilibria in 253 optimizer attempts, plus two deliberately poor policies with known nonzero gains. They use 1–16 signals, endpoint priors, mixed locks, nearly parallel payoff hyperplanes, and coincident ties. [measured@AMD EPYC 9V74, 1 vCPU]

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 proto/signal_switch_oracle.py check
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 proto/signal_switch_oracle.py solve --signals 16 --types 32 --locked --shape near-parallel --prior 3751
```

## Next experiment

For any fixed $q$, its worst-case payoff is affine in the prior. Use the crossing of two such lines to decide where the exact reference must solve next. Certify a whole interval whenever one minimizing strategy is optimal at both endpoints. Compare intersection queries with midpoint queries, and compare the resulting preparation cost with solving a single prior directly. Weighted-sum intersection search has established prior art. [Aneja and Nair, 1979](https://doi.org/10.1287/mnsc.25.1.73)
