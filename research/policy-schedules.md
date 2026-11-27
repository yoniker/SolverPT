# Compiled strategies and exact exploitability in Signal Switch

Signal Switch is a fictional-points game with public modes. A locked starting probability $p$ determines which of two setups the first player privately chooses. In each mode the first player sees a private type and both players choose between two labels. Either player's downstream decisions can have fixed distributions.

## Solver

For a given mode, let $q$ be the second player's probability of label 1. Each free type compares two affine payoffs in $q$ that cross at its hinge. A locked type contributes the prescribed mix. The sum of the first player's optimal payoffs is a convex piecewise-linear function of $q$. The second player picks its smallest minimizer.

The right slope $d_i(p)$ at each hinge $q_i$ is affine in $p$. For any $p$, the slopes are nondecreasing with $i$, so the minimizer is the first hinge with a nonnegative right slope. The two endpoints are included. The final endpoint serves as a fallback when the slope is negative everywhere.

Compute the optimal indices at $p=0$ and $p=1$. Every slope outside the intervening index range keeps its eligibility for all $p$. Every intervening slope changes eligibility once in the same direction. Their sign-change thresholds are already ordered by hinge, with the order reversed if the optimum moves left. An integer sweep calculates the full schedule of optimal strategies. If several changes happen at the same tick, it takes the final minimizer for that tick. A small table indexes the ranges by the high bits of $p$.

For a fixed optimum $q$, free types play their better label. At an interior hinge, assign the tied types a common probability that makes the payoff slope zero when their strategy is held fixed. The left and right slopes bound zero and linear interpolation gives the exact mixture. At either endpoint the inward derivative sign is sufficient. A fixed second-player decision supplies $q$ directly.

A root edit changes one probability. Mode lookups then use their current schedules. Changing one first-player lock rebuilds the schedule and payoff sums for its mode only. A second-player lock simply changes the selected probability for that mode. Fixed distributions are used during the solve and during both best responses.

## Exact exploitability

Each mode stores cumulative sums of the two payoff columns in hinge order, with separate sums for the two setups. For a candidate first-player strategy given by its cutoff and tie mix, two adjacent sums give its expected payoffs $v_0,v_1$ against the second player's labels. The same tables give the first player's best-response value $F(q)$ against any $q$ by using $q$ as the cutoff.

With $u=(1-q)v_0+qv_1$, the exact gains from unilateral changes are

$$
g_1=F(q)-u,
qquad
g_2=u-\min(v_0,v_1).
$$

If the second player is locked, its best allowed payoff is its current payoff and $g_2=0$. If the first player's cutoff equals $q$, it is already a best response and $g_1=0$ even for a deliberately bad mix at the hinge. In this case the sign and magnitude of $v_1-v_0$ give $g_2$ directly. The code uses exact integers and reports both gains as fractions per mode. The mean exploitability is half their sum averaged over the public modes. Every feasible deviation counts, including those outside the candidate's cutoff representation.

A check of one compact policy uses a constant number of payoff sums. Checking the whole game costs $O(M)$ for $M$ modes, compared with $O(MS)$ for a terminal scan with $S$ types per setup. The proof assumes the payoff form above and the locked starting mixture. The implementation uses 65,537 prior ticks and 1,025 downstream probability ticks. A tied type's returned probability is an exact rational. A prior edit is $O(1)$ before a policy is read. Materializing all compact mode policies still requires work per mode. [estimate+math]

## Measurements

One pinned Linux x86-64 vCPU on AMD EPYC 9V74 with GCC 14.2.0 and the build flags below. Each of six processes runs both methods on 4,096 modes with 64 types per setup, for 2,097,152 terminal payoff cells. Method order alternates. Near uses a random prior within 128 ticks of the center. Wide alternates the endpoints. Local changes one lock at a time. Mixed also changes the root probability while both players have an active downstream lock. Every timed edit reads all 4,096 compact mode policies. [measured@AMD EPYC 9V74, 1 vCPU]

Times are in milliseconds. Each pair reports the median of per-process p50 and p95. The check columns compare both calculations on the same scheduled strategies. The end-to-end columns include the edit, reading all compact policies, and checking them.

| Edits | Full terminal check | Exact payoff-summary check | Direct solve and full check | Scheduled solve and summary check |
|---|---:|---:|---:|---:|
| Near | 1.979 / 2.195 | 0.124 / 0.207 | 2.232 / 2.509 | 0.242 / 0.378 |
| Wide | 1.947 / 2.109 | 0.156 / 0.288 | 2.295 / 2.557 | 0.303 / 0.560 |
| Local | 1.985 / 2.241 | 0.124 / 0.183 | 2.261 / 2.554 | 0.244 / 0.357 |
| Mixed | 1.998 / 2.223 | 0.137 / 0.343 | 2.288 / 2.603 | 0.272 / 0.694 |

All 16,896 edited profiles had exactly zero gain on both sides. The exact summary check and full scan returned identical fractions in every scheduled mode. Setup took a median of 41.2 ms for the scheduled solver and 29.9 ms for the direct solver. Local edits followed by reading just the first 32 modes took 9.4 µs scheduled and 7.1 µs direct at p50. Peak benchmark process RSS was 42,840 KiB. The binary was 81,616 bytes. These measurements use one synthetic game family on one cloud CPU. [measured@AMD EPYC 9V74, 1 vCPU]

The full CSV is in `research/schedule_benchmark.csv`. It preserves both paths, the tails, the setup time, and the first-32-mode query timings.

## Reproduce

```sh
g++ -std=c++17 -O3 -DNDEBUG -Wall -Wextra -Werror proto/signal_switch_schedule.cpp -o /tmp/signal_switch_schedule
/tmp/signal_switch_schedule check
/tmp/signal_switch_schedule solve 64 32768 7 --lock-first 7 31 333 --lock-second 7 67
taskset -c 1 /tmp/signal_switch_schedule bench 4096 128
taskset -c 1 /tmp/signal_switch_schedule bench 4096 128 schedule-first
```

The solve example fixes the first player's type 31 in mode 7 and the second player's decision in mode 7. Each lock number is a label-1 probability out of 1,024. Use `-1` to unlock a decision. Type numbers 0–63 and 64–127 belong to the first and second setups respectively.

The built-in check compares all 65,537 prior settings in six representative modes against the direct solver. It verifies the exact gains from both fast and terminal calculations on 1,209 candidate policies, including cases whose exploitabilities are known to be 50 and 25 points. Address and undefined-behavior sanitizer runs passed the check and an interleaved edit benchmark. [measured@AMD EPYC 9V74]
