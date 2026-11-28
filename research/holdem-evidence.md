# Evidence for the Hold’em solver

## Supplied papers and implementations

| Input | Evidence applied to SolverPT |
| --- | --- |
| `CFR.pdf` | Zinkevich et al. bound overall regret by the sum of counterfactual regrets at information sets. In a two-player zero-sum game the average strategy converges toward equilibrium. SolverPT keeps separate strategies for each live two-card combination at a decision and audits the returned average profile. [CFR paper](https://proceedings.neurips.cc/paper_files/paper/2007/hash/08d98638c6fcd194a4b1e6992063e944-Abstract.html) |
| `CFR+plus.pdf` | Tammelin’s alternating vector-form CFR+ floors cumulative regrets at zero and uses linearly weighted averaging, optionally after a delay. The paper reports faster convergence in iterations on its benchmark, and discusses the compressibility of nonnegative regrets. SolverPT exposes the no-delay update as `solve.algorithm = "cfr_plus"`. [CFR+ report](https://arxiv.org/abs/1407.5042) |
| `jesolver_free_1085.zip` | The archive contains Windows x86-64 AVX2 and AVX-512 builds, Intel OpenMP, TBB malloc, and a startup script. The script documents thread limits and configures NUMA, prefetch, SIMD width, and evaluator mode or cap by CPU. These are concrete evidence of hardware-specific tuning. The inspection was static. |
| `PioUpdater.exe` | The PE metadata identifies a Windows .NET GUI executable. Its strings identify the Pio updater, product manifests, installer downloads, and self-updates. It provides installation evidence. A Pio solver executable or a matched vendor benchmark is needed for solver performance evidence. |

The baseline uses Brown and Sandholm’s Discounted CFR parameters `(1.5, 0, 2)`. In the alternating traversal, SolverPT applies the common positive-regret multiplier during the existing node update. For positive regrets $R_a$ and multiplier $d > 0$, $dR_a / \sum_b dR_b = R_a / \sum_b R_b$, so the next pass’s regret-matched policy is the same in exact arithmetic. The change removes a separate regret-array walk and one encode/decode cycle per updated region in compressed mode. Floating-point and 16-bit quantization can change the measured convergence trajectory. [Discounted CFR paper](https://doi.org/10.1609/aaai.v33i01.33011829)

## What the audit covers

Every best-response walk starts at the root and visits the full configured tree with the original ranges and exact card-removal weights. At a locked decision it applies the specified action distribution. At any free decision the responder can choose the best action per combo, even if the displayed strategy never reaches it. For a rake-free spot the two profile values cancel, so exploitability in chips is half the sum of the best-response values. For raked spots the walk also measures both profile values and subtracts them. The metric is a full enumeration with floating-point arithmetic.

The nodelock update applies all edits to the compiled tree before auditing the previous average profile. Passing that audit makes the profile immediately usable with the new locks. A failed accuracy check triggers fresh iteration on the same tree.

## Measurements

Linux x86-64, AMD EPYC 9V74 with a two-vCPU quota and two Rayon workers, Rust 1.100.1, release build. Each cold run starts a fresh process. The timer includes building the tree, choosing sizes if enabled, training, and the audits. RSS is the process high-water mark. Targets and stopping times are measured at audit checkpoints.

| Spot | Public nodes | Result (% pot) | Elapsed | Peak RSS |
| --- | ---: | ---: | ---: | ---: |
| River, fixed sizes, f32 | 21 | 0.0960 | 3.74 ms | 2.59 MiB |
| River, automatic sizing, f32 | 69 | 0.0546 | 8.85 ms | 2.63 MiB |
| Turn, fixed sizes, f32 | 3,237 | 0.0991 | 630 ms | 4.94 MiB |
| Flop, fixed sizes, f32 | 372,568 | 0.09971 | 75.59 s | 202.82 MiB |
| Flop, i16, 5-second budget | 372,568 | 17.74 | 5.18 s | 138.43 MiB |

The turn passed 0.5% in 263 ms. On that spot, CFR+ passed 0.1% in 1.22 s after 448 iterations, versus 272 iterations for Discounted CFR. At a matched 1,000 iterations in i16, discounting in the node update reduced turn time from 3.99 s to 3.11 s. The terminal exploitability moved from 0.1805% to 0.2017%. The compressed mode used fewer bytes but the f32 run was faster and more accurate on this turn spot.

The f32 flop passed 0.5% in 34.55 s and 0.1% at iteration 304. This spot still needs about 17× and 15× speedups respectively to hit the two time ceilings on the measured CPU. The Linux release executable uses 1.94 MiB of disk space.

The river session accepted a combo-specific edit, re-audited the prior profile to 0.09595% pot, and reused it in 0.018 ms. Repeating the edit reused the same profile in 0.017 ms. Separate tests also force fresh training and check the expected change in betting strategy.

```sh
cargo build --release --locked
RAYON_NUM_THREADS=2 target/release/solverpt solve examples/river.toml
RAYON_NUM_THREADS=2 target/release/solverpt solve examples/auto-river.toml
RAYON_NUM_THREADS=2 target/release/solverpt solve examples/turn.toml
RAYON_NUM_THREADS=2 target/release/solverpt solve examples/flop.toml
```

For the five-second flop row, set `memory = "i16"` and `time_limit_ms = 5000` under `[solve]` in a copy of the flop example. Performance on the MacBookPro11,4 and Pixel 9a still requires measurements on those devices.
