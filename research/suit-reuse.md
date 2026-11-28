# Exact suit reuse during SolverPT training

JESolver's reported locks can share storage across suit-equivalent turns. SolverPT instead derives its admissible suit permutations from the entire game, including the exact user locks. It shares training work only under those permutations. The public tree and the best-response auditor still contain every physical deal. [JESolver lock probe](jesolver-implementation.md#suit-reuse-and-the-meaning-of-a-lock)

## What is shared

Enumerate the 24 possible suit permutations. Retain the ones that preserve the flop as a set, fix already exposed turn and river cards, and preserve the exact weight of every combo in both root ranges. For each surviving permutation, follow the corresponding physical histories and compare the labeled betting edges, payoffs, and lock distributions. Each locked hand's action probabilities must match those of its permuted counterpart. This also checks games whose sizing menus differ by future board.

At a future chance node, use only permutations that fix that public history. Choose the lowest physical card in each orbit as its representative. If a permutation $g$ sends representative card $c$ to an equivalent physical card $d$, its counterfactual payoff for hero hand $g(h)$ equals the representative's payoff for $h$ with the same fixed constraints and permuted reaches. The engine copies action probabilities within each hand orbit before chance can occur. Both incoming reach vectors then satisfy the required invariance, including in floating-point arithmetic. Later-street correspondence follows by composing the suit maps.

The trainer visits each representative once. It adds the result back in each physical card's order with the physical card's combo map. For example, the chance factor remains $1/45$ at a flop deal for each compatible pair of private hands, even with fewer training representatives. This retains card removal and every physical outcome's mass. An aliased decision stores the representative node and its combo permutation. It needs no separate regret or strategy array. When inspection or the full audit reads that decision, it decodes and remaps the representative's strategy.

A unilateral lock on a future club board may change decisions before that board is dealt. SolverPT drops a permutation that moves such a lock to an unlocked node, or moves a locked combo to a different mixture. A correctly relabeled pair of locks can retain the permutation. If an edit changes the admissible plan, the current implementation builds new training arrays and restarts the iterations. The established full-tree audit still follows all actual locks and allows all deviations at every unlocked node.

## First matched runs

Measurements use two workers on AMD EPYC 9V74 with a two-vCPU quota. Each pair runs the same configured spot and checks both best responses on its full physical tree. Training state is the sum of regret and strategy arrays, separate from the plan and public tree. The wider spot uses four sweeps. The other rows use 16. [Raw comparisons](suit-reuse-results.csv)

| Spot | Admissible suit permutations in use | Training time, physical → shared | Training state, physical → shared | Full residual, physical → shared |
| --- | ---: | ---: | ---: | ---: |
| One-size three-bet, two-tone | 2 | 3.02 → 2.03 s | 140.65 → 85.69 MB | 16.684 → 16.707% pot |
| One-size three-bet, monotone | 6 | 3.08 → 1.03 s | 140.65 → 40.70 MB | 14.643 → 14.640% pot |
| One-size three-bet, paired locks | 2 | 3.10 → 2.02 s | 140.65 → 85.69 MB | 16.649 → 16.630% pot |
| One-size three-bet, asymmetric range | 1 | 3.03 → 3.20 s | 140.65 → 140.65 MB | 16.560 → 16.560% pot |
| One-size three-bet, unpaired lock | 1 | 3.24 → 2.86 s | 140.65 → 140.65 MB | 13.477 → 13.477% pot |
| Two-size single-raised | 2 | 23.28 → 12.17 s | 3,696.66 → 2,248.66 MB | 267.429 → 267.429% pot |

The one-size two-tone plan took 31 ms to prepare and used 4.89 MB of auxiliary memory. Peak process memory fell from about 205 MiB to 156 MiB. The wider flop used 25.73 MB for the suit plan and peaked at about 2.47 GiB, down from 3.80 GiB. Timing differences between identity-group runs reflect measurement variation. Every numerical comparison uses its own full audit. Floating-point updates and explicit symmetry before chance can change the optimization trajectory.

The grouped solve and audit are available in the benchmark. Reference-device timings and wide-flop convergence to the accuracy targets are still open.

```sh
cargo build --release --locked --example bench_suits
export RAYON_NUM_THREADS=2
target/release/examples/bench_suits examples/flop.toml physical 16 16
target/release/examples/bench_suits examples/flop.toml reuse 16 16
target/release/examples/bench_suits research/fixtures/flop-paired-suit-locks.toml reuse 16 16
```
