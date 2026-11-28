# Signal Switch with private information on both sides

## Question

Does strategy lookup stay compact when both players have private information? The [earlier prototype](policy-schedules.md) proved and measured a one-dimensional case. This experiment adds a private bit to the second player, so its two decisions can use independent probabilities. The game awards fictional points.

## Game and exact reference

A public mode has two hidden setups and the same number $S$ of equally likely first-player types in each setup. A locked root mixture assigns probabilities $1-p,p$ to the setups. The first player knows the setup and type. The second player knows a uniform private bit. Each player picks one of two labels. Both players know the mode. A type can have a fixed label distribution, and either second-player decision can be locked.

Let $q=(q_x,q_y)$ give the probability of label 1 for each second-player bit. A first-player action with score coefficients $(c,a,b)$ returns $c$ plus $2a$ if the bit is 0 and label 1 is chosen, or $2b$ if the bit is 1 and label 1 is chosen. The expectation seen by the first player is $c+aq_x+bq_y$. For a free type take the maximum of its two affine action values. For a locked type take their prescribed mixture. Write $F_z(q)$ for the resulting average within setup $z$. The second player minimizes $(1-p)F_0(q)+pF_1(q)$ on the unit square with its locked coordinates fixed.

Every free type has at most one line of indifference. Within a cell cut out by these lines the objective is affine, so a minimum is attained at a cell vertex. Intersect pairs of indifference lines and boundary lines. Keep intersections in the feasible domain and score every type at each one. A single locked coordinate reduces the feasible domain to a segment. Two locks fix a point. Constant differences and coincident lines need no pair intersection of their own. This reference takes $O(N^3)$ time and $O(N^2)$ candidate storage for $N=2S$ types. [estimate+math]

## Batched strategy lookup

For each boundary or indifference line, sort its feasible intersections along one coordinate. Between consecutive intersections the best action at every free type is constant. Maintain the sum of the active affine payoff forms for each setup, initialized just before the first crossing. A crossing changes only the corresponding type's contribution. At a tied point either action gives the same value, including when several crossings coincide. Each pair can be scored once. With one fixed coordinate, sweep only its feasible segment. With both coordinates fixed, score the fixed point.

For a scored vertex the value is affine in the prior tick. The lower envelope of these lines is the exact game value across all priors. Sort slopes from largest to smallest and keep the lowest intercept at equal slope. Each new line can beat the current envelope only on a suffix of ticks. Compute its first strictly better integer tick and remove any previous interval it covers completely. The intervals store a minimizing second-player policy. A query finds the interval by binary search and can then recover both strategies and check them.

The line sweep and envelope construction take $O(N^2\log N)$ time and $O(N^2)$ temporary space with two free coordinates. One locked coordinate reduces construction to $O(N\log N)$ time and $O(N)$ space. The steady schedule stores $R$ optimal intervals and looks up a minimizing vertex in $O(\log R)$. Worst-case $R$ is bounded by the number of candidate vertices and the number of supported prior ticks. Small schedules in the benchmark are empirical. Ordered line sweeps are established computational geometry. [estimate+math] · [Edelsbrunner and Guibas, *Topologically Sweeping an Arrangement*](https://pub.ista.ac.at/~edels/Papers/1989-01a-TopologicalSweep.pdf)

### Prune within each line

Along a swept line, both setup value functions are convex in the same coordinate $t$. Let $t_0$ and $t_1$ be their leftmost minimizers. At a point before both, moving to $\min(t_0,t_1)$ weakly lowers both values. At a point after both, moving to $\max(t_0,t_1)$ does the same. Both setup weights are nonnegative, so deleting the outer vertices preserves the minimum at every prior. Every retained vertex is feasible and every discarded one has a dominating replacement on the same line.

The sweep skips output while both right slopes are negative. It outputs vertices from the first nonnegative setup slope and stops after both are nonnegative. The final point on a line is a fallback for any setup that decreases through the domain. Process all coincident crossings before checking the slopes. This can retain the same geometric point on several lines, so the count is the number of records passed to the global envelope. Sorting the retained records gets cheaper. The worst-case build bounds stay the same. [estimate+math]

## Recover both strategies

For a minimizing $q$, select the better label at each strictly ranked free type and honor every first-player lock. Write the weighted payoff gradient for the resulting first-player policy as $g$. Changing the label mix $	heta_i$ at a tied free type adds $	heta_i d_i$ to the gradient, where $0\le\theta_i\le1$ and $d_i$ is its weighted gradient difference. The second player's coordinate is a best response when the corresponding component of $g$ is zero in the interior, nonnegative at 0, or nonpositive at 1. A locked coordinate imposes no gradient condition. Convex optimality of the minimizing $q$ ensures a feasible choice of tie mixes.

Reverse the endpoints of tie segments with negative $x$ component. This makes the total allowable added $x$ mass an interval $[L,U]$. For a fixed mass, the minimum and maximum $y$ gradients are fractional knapsack solutions. Sort the positive-$x$ segments by their ratio $d_y/d_x$ and fill from one end. Zero-$x$ segments can independently improve the chosen extremum. The best mass before the interval constraint is the sum of the improving segments. Clamp it to $[L,U]$ and fill in ratio order. This finds the extreme $y$ gradients under the $x$ condition. Choose the appropriate extreme for a one-sided $y$ condition or interpolate them to make $y=0$. The construction uses $O(N+T\log T)$ work for $T$ active tied types. [estimate+math]

The audit reads the displayed probabilities and scores directly. It takes the maximum at each free first-player type and tries every allowed pure second-player corner. The two gain numerators share a positive denominator. Zero for both is exact equilibrium. A type with zero setup weight contributes zero to the certificate.

## Scope and numerical bounds

The reference supports 1–128 types per setup, payoff coefficients in $[-32,32]$, prior ticks out of 4,096, and lock ticks out of 64. Coordinates returned by line intersection are rational. Signed 64-bit integers suffice for score sums and signed 128-bit integers suffice for the audit. A point denominator is at most $2^{13}$. A free tie contributes at most $2^{24}$ to the oriented $x$ mass, and either weighted gradient component has absolute value at most $2^{30}$. A knapsack extreme has at most one fractional segment. Combining two such extremes gives a denominator at most $2^{79}$ before allowing for the lock grid. The audit numerator is bounded by $2^{125}$ in absolute value. [estimate+math]

## Reproduce the experiment

```sh
g++ -std=c++17 -O3 -DNDEBUG -Wall -Wextra -Werror proto/signal_switch_two_signals.cpp -o /tmp/signal_switch_two_signals
/tmp/signal_switch_two_signals check
/tmp/signal_switch_two_signals solve 20 300 17 -1
taskset -c 1 /tmp/signal_switch_two_signals bench 12 128
taskset -c 1 /tmp/signal_switch_two_signals bench 12 128 schedule-first
```

The solve command uses 20 types per setup, a root probability of $300/4096$, and a lock of $17/64$ on the decision for the first private bit. Use `-1` for a free decision. The checks compare every unpruned swept vertex and both exact payoff sums with the reference, then compare all 4,097 prior ticks in 72 test modes for both schedules. They audit 1,729 equilibrium profiles and two hand-computed nonzero gains. Test cases include parallel and coincident lines, both endpoint priors, and cases with both second-player coordinates locked. Address and undefined-behavior sanitizer runs cover the checks and a small benchmark. [measured@AMD EPYC 9V74]

## Measurements

Six processes on one pinned EPYC 9V74 vCPU, Linux x86-64 and GCC 14.2.0. Each process uses the same 12 seeded modes per size and condition and 128 prior queries per mode. Build order alternates across processes. One-lock cases fix one second-player coordinate and lock about one in seven first-player decisions. Every one of the 92,160 scheduled queries matched the reference value and had exact zero mean best-response gain. Times below are medians across modes and repeated processes. Lookup timings average the batch within each run. [measured@AMD EPYC 9V74, 1 vCPU]

| Types per setup | Second-player coordinates free | Scored vertices | Saved intervals | Reference build, ms | Sweep and envelope, ms |
|---:|---:|---:|---:|---:|---:|
| 8 | 2 | 125 | 11 | 0.0068 | 0.0173 |
| 16 | 2 | 424.5 | 18.5 | 0.0420 | 0.0624 |
| 32 | 2 | 1,606 | 35.5 | 0.2782 | 0.2681 |
| 64 | 2 | 6,185.5 | 65 | 2.0496 | 1.1122 |
| 128 | 2 | 24,061 | 118.5 | 15.3839 | 4.6942 |
| 128 | 1 | 142 | 63.5 | 0.0950 | 0.0167 |

In this benchmark at 128 types per setup with both coordinates free, no schedule retained more than 126 intervals. The lookup took 0.037 µs per query and recovering and auditing both strategies took 6.53 µs per query. A lookup using a scan of the prepared vertex scores took 73.6 µs before recovery. Cold construction of the scheduled solver was slower on the smallest modes. Peak process RSS was 9,728 KiB with both methods resident for comparison. The raw measurements are in [two-signal-benchmark.csv](two-signal-benchmark.csv). [measured@AMD EPYC 9V74, 1 vCPU]

### Pruning results

A second run with the same seed and build-order protocol compared both sweep versions in each trial. Each checked 92,160 equilibria against the direct value and full audit. Median candidate records and total build times are below. `solve` uses the pruned schedule. The raw measurements are in [two-signal-pruning.csv](two-signal-pruning.csv). [measured@AMD EPYC 9V74, 1 vCPU]

| Types per setup | Free coordinates | Candidate records, full → pruned | Full build, ms | Pruned build, ms |
|---:|---:|---:|---:|---:|
| 8 | 2 | 125 → 109 | 0.0172 | 0.0170 |
| 32 | 2 | 1,606 → 1,222 | 0.2676 | 0.2606 |
| 64 | 2 | 6,185.5 → 4,316.5 | 1.1553 | 1.0828 |
| 128 | 2 | 24,061 → 15,592.5 | 4.8592 | 4.2082 |
| 128 | 1 | 142 → 64 | 0.0160 | 0.0131 |

At the largest two-coordinate size, median direct setup was 15.1843 ms. The pruned version retained a median 118.5 strategy intervals. Its median prepared lookup took 0.0344 µs, followed by 6.1772 µs to recover and audit both strategies. Peak process RSS was 9,856 KiB with all methods present. [measured@AMD EPYC 9V74, 1 vCPU]

## Pick up here

The two-signal benchmark uses one deterministic family of payoffs clustered around different setup optima. Add a family with many nearly parallel indifference lines and with many coincident ties. Check whether the number of schedule intervals stays compact and quantify how tie count changes recovery cost. Start with `check` and preserve the exact terminal audit as a control for any cached certificate.

A linear lower bound on interval count already holds in one dimension with a continuous prior. Put distinct hinges $h_j$ in $F_0(x)=\sum_j |x-h_j|$, with $F_1(x)=-Cx$ and $C>0$. As the prior rises, the increasing tilt makes each successive hinge from the median up optimal on an interval. A finite prior grid caps the retained count. The precise worst-case growth with two free coordinates remains open here. [estimate+math]
