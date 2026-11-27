# Stage 0, Step 1 · Exact re-solving in an offline points game

The supplied handoff identifies Step 1 as the state-of-the-art survey. This milestone pairs the survey with one experiment on strategy locks in **Signal Switch**, a two-player zero-sum game with fictional points.

## Research map

| Method | Evidence and implications |
|---|---|
| Sequence-form linear programming | Perfect recall permits realization plans with linear flow constraints and a payoff operator sparse in the size of the explicit game. It gives an exact reference for rational, tractable instances. Exact construction and LP solve cost still depend on the representation. [paper · von Stengel 1996](https://doi.org/10.1006/game.1996.0050) |
| CFR and CFR+ | CFR bounds global regret by summed positive local counterfactual regret. CFR+ uses nonnegative cumulative regrets and alternating updates. The corrected analysis gives an $O(T^{-1/2})$ bound for the linearly weighted realization-plan average. The CFR+ report's order-of-magnitude empirical improvement over CFR in Fig. 1 is measured in iterations. [paper · CFR §3, Theorems 3–4](https://proceedings.neurips.cc/paper_files/paper/2007/file/08d98638c6fcd194a4b1e6992063e944-Paper.pdf) · [paper · CFR+ §§2–4](https://arxiv.org/abs/1407.5042) · [paper · corrected analysis, §§3.3](https://arxiv.org/html/1810.11542) |
| Predictive CFR+ and first-order saddle methods | PCFR+ reported gaps 3–6 orders smaller at iteration 500 on Battleship and pursuit-evasion, with varying relative gains across games. Suitable dilated regularizers and first-order methods can achieve $O(1/T)$ averaged gap with linear-time proximal updates and game-dependent constants. Runtime depends on payoff application cost and convergence on the target game. [paper · predictive CFR+ §7 and Fig. 2](https://www.mit.edu/~gfarina/2021/predictive-approachability-aaai21/predictive-approachability.aaai21.pdf) · [paper · dilated regularizers §§4–5](https://arxiv.org/html/2105.12954) |
| Locks and exact verification | A fixed local distribution is a singleton behavior constraint. In sequence form it is $x_{Ia}=\ell_a x_{p(I)}$. Compute a best response by weighting histories with chance and opponent reach, then choosing a single action per information set or applying its locked distribution. A branch with zero incumbent own reach can still matter for a deviation. [paper · constrained regret minimization §5](https://proceedings.mlr.press/v70/farina17a/farina17a.pdf) · [paper · exact best response §§2–4](https://ijcai.org/proceedings/2011/54) |
| Factorization and reuse | Exact payoff factorizations reduce matrix-vector costs when structure survives compilation. Safe subgame replacement needs opponent boundary counterfactual values. Parametric LP provides regions of basis optimality, and affine-policy sensitivity is already known in dynamic programming. These precedents preclude a novelty claim for sensitivity intervals or local verification by themselves. [paper · payoff factorization](https://arxiv.org/html/2112.03804) · [paper · safe decomposition](https://arxiv.org/abs/1303.4441) · [paper · parametric LP](https://doi.org/10.1287/mnsc.18.7.406) · [paper · Bellman policy sensitivity §2.1](https://doi.org/10.1239/jap/1324046012) |

For a fixed game and feasible strategy pair $(x,y)$, mean best-response gain equals half the saddle gap,

$$
E(x,y)=\tfrac12\left[\max_{x'\in X_\ell}x'^\top A y-\min_{y'\in Y_\ell}x^\top A y'\right].
$$

The feasible sets include all locks on the corresponding player. An unrestricted diagnostic can be large even at a constrained equilibrium. For example, a locked zero-point action with a free one-point alternative gives an unrestricted mean gain of half a point when the other player has no decisions. [estimate+math]

Two lower bounds explain why representation matters. Writing an explicit table costs $\Omega(N)$ for $N$ entries. A verifier that can only probe individual terminal payoffs also needs $\Omega(N)$ worst-case probes if a single unqueried action can flip a fixed strategy from exact equilibrium to a one-point deviation. Neither bound applies to a structured payoff rule that supplies stronger information. Deterministic matrix-vector oracle bounds for finding equilibria concern arbitrary bounded-entry matrix games and count oracle calls. [estimate+math] · [paper · oracle lower bound](https://arxiv.org/html/2412.06990#S6.SS1) · [paper · oracle upper bound](https://arxiv.org/html/2601.02347#S1)

## Signal Switch

Player A privately chooses a setup $z\in\{0,1\}$ at a root locked to $\Pr[z=1]=p$. Chance reveals a public mode $m$ to both players and a uniform private type $t$ to A. Both choose one of two labels simultaneously. B knows the mode. A knows the mode, setup, and type. Each cell awards a signed integer score to A and its negative to B. Every downstream decision can be locked to a fixed mixture.

Write $q_m$ for B's probability of label 1. For a type, A's two action payoffs are affine functions $a(q),b(q)$. Its optimum payoff is $\max(a(q),b(q))$ when free and $(1-\ell)a(q)+\ell b(q)$ when locked. Average these optimum payoffs over types for each setup to obtain convex piecewise-linear $F_{m,z}(q)$. B minimizes

$$
H_m(q;p)=(1-p)F_{m,0}(q)+pF_{m,1}(q).
$$

Due to the fixed root mixture and public modes, feasible downstream deviations are independent by mode. A constrained saddle point in every mode is a saddle point for the entire game.

1. **Direct solve.** Sort the crossing points of free types and compile the left and right slopes for both setups at each crossing. For a particular $p$, binary search for the first breakpoint with nonnegative right slope, or return the right endpoint when all interior slopes are negative. A locked B uses its declared $q$.
2. **Reconstruct A.** Free types take their better label. For an interior optimum, assign tied types a common probability $\theta=-D_-/(D_+-D_-)$ of their label with the higher slope, where $D_-,D_+$ are the weighted slopes of $H_m$. Then the payoff against B has slope zero when A's strategy is frozen. If both slopes are zero, any tie mix works. At the left and right endpoints the respective one-sided sign makes B's endpoint a best response. The generator puts all free type crossings in the interior, which suffices for the endpoint implementation.
3. **Index validity.** A cached interior breakpoint remains optimal precisely when $D_-\le0\le D_+$. At an endpoint only the inward inequality applies. Each derivative is affine in $p$, so intersecting the conditions gives a closed interval. Keep the largest lower endpoint and smallest upper endpoint in indexed heaps. On a prior edit, re-solve modes whose interval excludes the new prior. Retain B's breakpoint on surviving modes and decode A's tie mix using the new prior. A local policy edit requires recompiling or re-solving only its own mode. If repairs exceed the cap, rebuild all mode strategies and both heaps.

The proof covers both full-game best responses. A uses best replies at every reachable free type and honors all fixed distributions. For B, at fixed A the per-mode payoff is linear in $q_m$. Step 2 gives its exact minimizing sign or equality. The prototype verifies this independently from terminal scores for the decoded profile, using integer comparisons and wide-integer products.

Let $M$ be the number of modes and $S$ the number of types per setup. Build time is $O(MS\log S)$ and storage is $O(MS)$. The direct method uses $O(M\log S)$ for a prior edit. With $k$ invalidated modes, a successful indexed repair takes $O(1+k(\log S+\log M))$, and its additional index storage is $O(M)$. The implementation caps heap repairs at $\max(1,\lfloor M/16\rfloor)$ before a full rebuild. An independent full scan and materialization of the entire explicit policy both cost $\Theta(MS)$. A compressed policy supports lookup of one type from the mode's breakpoint, tie mix, and that type's input row. [estimate+math]

The threshold is also an exact rule a player can inspect in this game. Each free type has a crossing $h_t$. It picks the label with the lower slope if $q_m<h_t$, the label with the higher slope if $q_m>h_t$, and uses the shared tie mix at equality. The expected gain from replacing a single free type's inferior pure action is that type's reach probability times the payoff gap between the labels, holding the other player's strategy fixed. This structure comes from the payoff rule and preserves exact equilibrium.

## Measurements

Linux x86-64, AMD EPYC 9V74, one vCPU pinned with `taskset -c 1`, GCC 14.2.0, `-O3 -DNDEBUG`. Fixed seed, $M=4096$, $S=64$ per setup, $2{,}097{,}152$ terminal payoff cells. A prior tick is $1/65{,}536$. Fixed downstream mixtures use a $1/1024$ grid. Six processes alternate method order. Each process runs 128 prior edits per scenario and 512 individual lock or unlock edits. The entries below are medians of per-process percentiles. Each pair gives the direct / indexed time. [measured@EPYC 9V74, 1 vCPU]

| Edit | Update p50, ms | Update p95, ms | With full verification p50, ms | With full verification p95, ms |
|---|---:|---:|---:|---:|
| Prior near center, ±8 ticks | 0.234 / 0.0004 | 0.374 / 0.676 | 2.276 / 2.401 | 2.660 / 2.927 |
| Prior near center, ±128 ticks | 0.229 / 0.061 | 0.376 / 0.658 | 2.284 / 2.320 | 2.692 / 2.835 |
| Prior alternates endpoints | 0.333 / 0.486 | 0.488 / 0.657 | 2.143 / 2.305 | 2.551 / 2.642 |
| One downstream lock or unlock | 0.0018 / 0.0014 | 0.0067 / 0.0072 | 2.073 / 2.044 | 2.509 / 2.350 |

All 10,752 edited profiles and 48 cold profiles had exactly zero mean best-response gain with the implemented locks. Both methods use mode-local calculation for a local edit. Creation, preprocessing, solving, and verification on cold runs had scenario/method median times of about 33–41 ms, with a max of 83.64 ms across runs. The worst edited time including verification was 48.17 ms. Peak process RSS was 35,356 KiB across runs. The Linux binary was 54,760 bytes and loads no pretrained data. [measured@EPYC 9V74, 1 vCPU]

Small prior edits improved median update time, with worse update p95 when many intervals invalidated at once. Full verification dominated the update and showed no consistent speedup. Scope is one synthetic game family with a fixed root policy and one chance-generated private type for A. Reference-device timings require calibration on the identical workload or on representative work units. Core count or peak GHz alone cannot calibrate this memory-and-branch-heavy code. [estimate+math]

```sh
g++ -std=c++17 -O3 -DNDEBUG -Wall -Wextra -Werror proto/signal_switch.cpp -o /tmp/signal_switch
taskset -c 1 /tmp/signal_switch 4096 128
taskset -c 1 /tmp/signal_switch 4096 128 index-first
```

Raw per-process timing summaries are in `research/benchmark.csv`. A separate sanitizer run exercised 1,000 randomized joint prior/lock updates, endpoint priors, and modes with all A decisions locked. [measured@EPYC 9V74]
