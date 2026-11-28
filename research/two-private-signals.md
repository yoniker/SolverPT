# Signal Switch with private information on both sides

## Question

Does strategy lookup stay compact when both players have private information? The [earlier prototype](policy-schedules.md) proved and measured a one-dimensional case. This experiment adds a private bit to the second player, so its two decisions can use independent probabilities. The game awards fictional points.

## Game and exact reference

A public mode has two hidden setups and the same number $S$ of equally likely first-player types in each setup. A locked root mixture assigns probabilities $1-p,p$ to the setups. The first player knows the setup and type. The second player knows a uniform private bit. Each player picks one of two labels. Both players know the mode. A type can have a fixed label distribution, and either second-player decision can be locked.

Let $q=(q_x,q_y)$ give the probability of label 1 for each second-player bit. A first-player action with score coefficients $(c,a,b)$ returns $c$ plus $2a$ if the bit is 0 and label 1 is chosen, or $2b$ if the bit is 1 and label 1 is chosen. The expectation seen by the first player is $c+aq_x+bq_y$. For a free type take the maximum of its two affine action values. For a locked type take their prescribed mixture. Write $F_z(q)$ for the resulting average within setup $z$. The second player minimizes $(1-p)F_0(q)+pF_1(q)$ on the unit square with its locked coordinates fixed.

Every free type has at most one line of indifference. Within a cell cut out by these lines the objective is affine, so a minimum is attained at a cell vertex. Intersect pairs of indifference lines and boundary lines. Keep intersections in the feasible domain and score every type at each one. A single locked coordinate reduces the feasible domain to a segment. Two locks fix a point. Constant differences and coincident lines need no pair intersection of their own. This reference takes $O(N^3)$ time and $O(N^2)$ candidate storage for $N=2S$ types. [estimate+math]

## Recover both strategies

For a minimizing $q$, select the better label at each strictly ranked free type and honor every first-player lock. Write the weighted payoff gradient for the resulting first-player policy as $g$. Changing the label mix $	heta_i$ at a tied free type adds $	heta_i d_i$ to the gradient, where $0\le\theta_i\le1$ and $d_i$ is its weighted gradient difference. The second player's coordinate is a best response when the corresponding component of $g$ is zero in the interior, nonnegative at 0, or nonpositive at 1. A locked coordinate imposes no gradient condition. Convex optimality of the minimizing $q$ ensures a feasible choice of tie mixes.

Reverse the endpoints of tie segments with negative $x$ component. This makes the total allowable added $x$ mass an interval $[L,U]$. For a fixed mass, the minimum and maximum $y$ gradients are fractional knapsack solutions. Sort the positive-$x$ segments by their ratio $d_y/d_x$ and fill from one end. Zero-$x$ segments can independently improve the chosen extremum. The best mass before the interval constraint is the sum of the improving segments. Clamp it to $[L,U]$ and fill in ratio order. This finds the extreme $y$ gradients under the $x$ condition. Choose the appropriate extreme for a one-sided $y$ condition or interpolate them to make $y=0$. The construction uses $O(N+T\log T)$ work for $T$ active tied types. [estimate+math]

The audit reads the displayed probabilities and scores directly. It takes the maximum at each free first-player type and tries every allowed pure second-player corner. The two gain numerators share a positive denominator. Zero for both is exact equilibrium. A type with zero setup weight contributes zero to the certificate.

## Scope and numerical bounds

The reference supports 1–128 types per setup, payoff coefficients in $[-32,32]$, prior ticks out of 4,096, and lock ticks out of 64. Coordinates returned by line intersection are rational. Signed 64-bit integers suffice for score sums and signed 128-bit integers suffice for the audit. A point denominator is at most $2^{13}$. A free tie contributes at most $2^{24}$ to the oriented $x$ mass, and either weighted gradient component has absolute value at most $2^{30}$. A knapsack extreme has at most one fractional segment. Combining two such extremes gives a denominator at most $2^{79}$ before allowing for the lock grid. The audit numerator is bounded by $2^{125}$ in absolute value. [estimate+math]

## Reproduce the reference

```sh
g++ -std=c++17 -O3 -Wall -Wextra -Werror proto/signal_switch_two_signals.cpp -o /tmp/signal_switch_two_signals
/tmp/signal_switch_two_signals check
/tmp/signal_switch_two_signals solve 20 300 17 -1
```

The last command uses 20 types per setup, a root probability of $300/4096$, and a lock of $17/64$ on the decision for the first private bit. Use `-1` for a free decision. The built-in check covers 577 exact equilibrium profiles and two hand-computed nonzero deviation gains, including degenerate crossings and both locked coordinates. [measured@AMD EPYC 9V74]

## Next experiment

Sort crossings along each line and maintain setup payoff coefficients as the active label changes. This avoids evaluating every type at every intersection. For a fixed vertex, its value is affine in the root probability, so a lower envelope of the vertex values can store its full strategy schedule. Compare against the exact reference and count the vertices retained by the envelope. Line-arrangement sweeps have strong prior art. [Edelsbrunner and Guibas, *Topologically Sweeping an Arrangement*](https://pub.ista.ac.at/~edels/Papers/1989-01a-TopologicalSweep.pdf)
