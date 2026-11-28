# Signal Relay with early choices for both players

## Game and regression case

Signal Relay is an original game played for fictional points. Chance deals correlated private types. The first player chooses a public route. The second player sees it, then chooses a public response. Both players see the route and response before choosing final labels simultaneously. Each player remembers its own type and earlier action. A lock sets the probability of action 1 at any decision.

In a one-type example, the first player's scores for route and response pairs $(0,0),(0,1),(1,0),(1,1)$ are $0,-2,2,0$. Both final labels give the same payoff. The shown policy chooses route 0 and response 0. Fixing both early actions gives zero exploitability. With both early decisions available, the first player can choose route 1 for a two-point gain and the second player can choose response 1 for a two-point gain. This tests both players changing which continuation they reach. [estimate+math]

## Reference solver and independent check

Sequence form stores each action's realization mass. Decision masses sum to the player's own predecessor mass, or to one at a first decision. Different decisions after alternative opponent actions can each have the same predecessor. A lock makes action 1's mass equal to the locked probability times the predecessor mass. At zero own reach the equality holds and the lock stays defined.

Write the feasible sets as $Ex=e,\ x\ge0$ and $Fy=f,\ y\ge0$. The payoff is $x^\top A y$, with chance folded into the terminal score matrix $A$. The two endpoint chance distributions are integer tables of equal total mass. A prior tick out of 4,096 interpolates them. Solve $\min e^\top v$ subject to $Fy=f$, $y\ge0$, and $E^\top v\ge Ay$. The inequality multipliers give $x$. The opposite price vector $u$ obeys $F^\top u\le A^\top x$. [Koller, Megiddo, and von Stengel, 1996](https://ai.stanford.edu/~koller/Papers/Koller%2Bal%3AGEB96.pdf)

HiGHS proposes both flows and price vectors. Scale numerical constraint rows before optimization and convert their prices back to the original row units. This helps when an exact lock has a very large denominator. Recover both flows and price vectors with sparse integer elimination on their original flow equations and active payoff equalities. Certify feasibility and equality of the two exact price objectives. Independently audit the displayed strategies by reading the original terminal score cells, weighting by chance and the opponent's full realization vector, and propagating exact best responses backward. At a free decision take the maximum or minimum as appropriate. At a locked decision take its prescribed mixture. Add all continuation values that share a predecessor. This includes deviations into branches with zero displayed own reach. Both gains must be exactly zero for the solver to accept a result. Failed reconstruction raises an error after one alternate optimizer attempt. [estimate+math]

## Run

The checked environment is Python 3.12.14, NumPy 2.3.5, and SciPy 1.17.0. The check verifies the two-point counterexample and agrees with exhaustive enumeration of pure continuation plans on six displayed profiles. It also verifies 144 equilibria with up to eight private types per player, endpoint priors, and early and late locks. [measured@AMD EPYC 9V74, 1 vCPU]

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 -B proto/signal_relay.py check
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 -B proto/signal_relay.py solve --types 4 --locked --lock a route.0 1/3 --lock b response.1.0 1/4 --lock a label.0.0.1 4/7
```

Decision names count from zero. `route.TYPE` is player A's early decision, `response.TYPE.ROUTE` is player B's early decision, and `label.TYPE.ROUTE.RESPONSE` is either player's final decision. The prior controls the chance table independently of those locks.

## Reuse after changing an early lock

An early lock at a first own decision gives $x_{I,1}=\lambda$, so only one entry of $e$ changes. Hold $y,v$ fixed at an exact solution and choose affine changes to $x,u$. Require $Ex(\lambda)=e(\lambda)$ and maintain $F^\top u=A^\top x$ on the positive support of $y$. Only sequences with zero upper slack can enter the support of $x$. The search tries the positive support first and can then admit zero-slack sequences. Find the rates by exact elimination and intersect the affine inequalities for nonnegative masses and lower slacks. If the search cannot extend, one exact anchor still covers its own probability.

For any retained probability the positive entries of $x$ satisfy $E^\top v=Ay$ on their support. The two prices therefore have the same objective as $x^\top A y$. Both remain feasible, proving equilibrium. Swapping players and negating the payoff lets the same implementation edit the other player's early response. Each returned profile is also independently audited. Other locks, the chance table, and the payoff data stay fixed throughout one cache. [estimate+math]

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 -B proto/signal_relay_locks.py check
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 -B proto/signal_relay_locks.py query --types 2 --early-lock b response.0.0 --lock a label.0.0.0 1/3 --prob 1/2 --prob 127/255
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 taskset -c 1 python3 -B proto/signal_relay_locks.py bench --trials 3 --queries 24
```

The check compares 347 profiles with fresh forward solves, including 267 at probabilities different from their anchors. The example serves both rational lock values using one optimizer solve. The benchmark compares 864 queries with zero exact exploitability and equal exact value on both paths. Near edits stay within 64 ticks of $1/2$ on a grid of 4,096 ticks. Sweeps span $[0,1]$. Times are medians of three 24-query traces on one CPU. Both methods reuse their LP structure, and the timed cached path includes the full audit. Raw measurements are in [relay-root-locks.csv](relay-root-locks.csv). [measured@AMD EPYC 9V74, 1 vCPU]

| Types per player | Changed lock | Trace | Direct, ms | Cached, ms | Solves out of 24 |
|---:|---|---|---:|---:|---:|
| 4 | First player | Near | 136.06 | 16.89 | 1 |
| 4 | Second player | Near | 159.00 | 17.85 | 1 |
| 8 | First player | Near | 412.16 | 68.83 | 2 |
| 8 | First player | Sweep | 378.16 | 396.10 | 15 |
| 8 | Second player | Near | 406.81 | 46.90 | 1 |
| 8 | Second player | Sweep | 403.13 | 331.47 | 13 |

For the eight-type near traces, cached first results took about 29 ms and verified hits about 0.7 ms at the median. Wide sweeps can pay for extra certificates with too little reuse, as the first-player sweep shows. [measured@AMD EPYC 9V74, 1 vCPU]

## Reuse after changing a later lock

A later lock gives $x_{I,1}-\lambda x_{p(I)}=0$. It changes one coefficient in $E$, so it can move both players' realization vectors and both price vectors. Choose supports whose payoff equalities are tight at an exact anchor. For each player, impose its flow equations and the equalities needed on the other player's support. On one side the lock changes one flow equation. On the other side it changes the upper payoff equality for the predecessor sequence if that equality is included.

Each changed system has the form $M(\delta)=M_0+\delta r c^\top$ with $\delta=\lambda-\lambda_0$. Given an exact anchor $z_0$ and any exact solution $s$ of $M_0s=r$, the path

$$
z(\delta)=z_0-\frac{\delta(c^\top z_0)}{1+\delta(c^\top s)}s
$$

satisfies the same right-hand side wherever the denominator is nonzero. This follows by substitution, even when the selected equations admit multiple solutions. If the changed coefficient's anchor contribution is zero, the anchor itself satisfies those equalities for every $\lambda$. [estimate+math]

On the interval containing the anchor, require positive denominators, nonnegative realization masses, and both feasible price inequalities. Multiplying by the positive denominators gives affine inequalities for all unchanged constraints. The single changed upper constraint is either an enforced equality or belongs to a constant upper path, so its slack is affine too. The supported equalities make both prices agree with the displayed payoff. Reject a denominator pole even when it is one of the interval bounds. If the chosen support fails to extend, try the zero-slack support or retain the anchor alone. Each displayed strategy also passes the independent whole-game check. [estimate+math]

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 -B proto/signal_relay_conditional.py check
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 -B proto/signal_relay_conditional.py query --types 2 --seed 54 --late-lock a label.0.0.0 --prob 1/2 --prob 127/255
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 taskset -c 1 python3 -B proto/signal_relay_conditional.py bench --trials 3 --queries 16
```

The check compared 277 whole-game profiles with fresh forward solves, including 203 nonanchor queries and 22 where a denominator changed. The example reuses one solve for both lock values. The test varies one lock at a time with fixed chance and payoffs. [measured@AMD EPYC 9V74, 1 vCPU]

The timing benchmark edited a final decision that had positive reach in a preliminary solve. That selection run was outside the timed traces. The direct path rebuilt the LP for each conditional lock, and the cached path did the same on each miss. Both paths independently audited every displayed strategy. All 384 compared values agreed exactly. Entries below are medians of three 16-query traces. Raw data are in [relay-conditional-locks.csv](relay-conditional-locks.csv). [measured@AMD EPYC 9V74, 1 vCPU]

| Types per player | Changed lock | Trace | Direct, ms | Cached, ms | Solves out of 16 |
|---:|---|---|---:|---:|---:|
| 4 | First player | Near | 115.54 | 192.90 | 14 |
| 4 | Second player | Near | 107.36 | 32.14 | 2 |
| 8 | First player | Near | 290.54 | 69.95 | 1 |
| 8 | First player | Sweep | 327.69 | 173.29 | 4 |
| 8 | Second player | Near | 358.07 | 104.01 | 3 |
| 8 | Second player | Sweep | 309.48 | 406.65 | 8 |

The early-lock CSV was run at commit `577a7c2` using the earlier proposal scaling. The conditional and scale results use numerical row normalization. Exact acceptance is the same for both.

## Cold scaling

Use the same game structure with more private types to measure the reference solver's scaling. [Design assessment and raw timings](design-assessment.md)
