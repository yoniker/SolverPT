# What separates JESolver and SolverPT

The matched suite covers twelve rake-free Hold’em starts on one demo flop and its turn and river continuations. All four river spots reached 0.1% pot with both solvers. SolverPT reached it on three of four turns, and JESolver reached it on all four. The wider flops show the largest gap. At about 21 seconds on the two-size three-bet flop, JESolver was at 0.943% pot and SolverPT at 19.46%. On the two-size single-raised flop, SolverPT's estimated training allocation exceeded its 2,048 MiB default budget. JESolver reported 765 MB peak during its capped run. [Matched suite](benchmarks.md#workload-coverage)

## What the executable shows

The supplied Windows archive contains two x86-64 executables. Both the inspected Windows AVX2 build and the official Linux AVX2 build lack named internal solver routines in their ordinary symbol tables. The Linux build runs the matched inputs and can be sampled while it works. In a one-worker profile on the three-bet flop, the sampled AVX2 instructions included hot loops at virtual addresses `0x4dde00` and `0x4de390`. These loops widen packed unsigned 16-bit values, convert them to floats, divide by the sum across two or three rows, and multiply the resulting weights into an input reach vector. Each AVX2 vector holds eight floats. This shows packed data and fused normalization and reach propagation in the shipped binary. The samples alone leave the optimizer schedule and the role of each packed array unresolved. [Official Linux build 1085](https://jesolver.com/download/free/linux/)

The same spot exposed a separate source of savings. JESolver's suit-isomorphism setting reuses equivalent card deals. Turning it off increased iteration cost from 36–39 ms to 63 ms and reported peak memory from 63 MB to 100 MB. Both runs represented the same physical chance outcomes. The current SolverPT training walk evaluates those outcomes separately. An exact port of suit reuse needs combo remapping and a way to split equivalent groups when a range or nodelock distinguishes suits. [JESolver commands](https://jesolver.com/cmdref.html) · [Open-source suit isomorphism](https://github.com/b-inary/postflop-solver/blob/9d1509fe5077d019825f833eed04b16d342dfda1/src/card.rs#L247)

## Cost per iteration on the matched three-bet flop

These runs used the same `Qs Jh 2h` ranges, 63 betting lines, and 64 iterations. They ran sequentially with two workers on AMD EPYC 9V74 under a two-vCPU quota. JESolver's reported time includes reporting during the solve. SolverPT training time subtracts game construction and separate exploitability audits.

| Engine and controls | Milliseconds per iteration | Exploitability after 64 | Peak memory |
| --- | ---: | ---: | ---: |
| JESolver AVX2 fast, suit reuse | 36.1–38.6 | 2.05–2.12% | 63 MB reported |
| JESolver AVX2 fast, explicit deals | 62.5 | 2.12% | 100 MB reported |
| JESolver AVX2 uncompressed, suit reuse | 44.0 | 2.00% | 86 MB reported |
| JESolver AVX-512 fast, suit reuse | 31.6 | 2.13% | 64 MB reported |
| SolverPT DCFR before payoff change | 229.9–236.6 | 1.65% | About 205 MiB RSS |
| SolverPT CFR+ before payoff change | 250.8 | 2.71% | About 205 MiB RSS |
| SolverPT DCFR with both runtime changes | 163.1 | 1.65% | About 205 MiB RSS |

In the single-worker SolverPT profile, rank and fold payoff functions took 1,541 of 3,367 samples. Another 452 samples landed in libc, largely in a memory-fill loop. Both payoff kernels were clearing a table of 1,326 doubles at each call to find the opponent's reach on the identical combo. That lookup corrects for counting a two-card blocker twice. Building both directions of the matching-combo map once per public board removes the repeated table clear and preserves the order of each payoff calculation. [Payoff kernels](../vendor/postflop-engine/src/terminal.rs)

With just this change, the narrow flop took 182.8–199.4 ms per DCFR iteration at 64 iterations. At 16 sweeps the two-size three-bet flop went from 1,022 to 810 ms per iteration and the one-size single-raised flop went from 1,201 to 1,071 ms. The reported root policies and both best-response values were identical at the matched sweep counts. Short turn comparisons were mixed. The optimization reduces repeated payoff work while the broader gap in traversal, state representation, and vector processing remains.

Specializing regret normalization for two-, three-, and four-action menus gives the compiler contiguous rows and fixed loop sizes. SolverPT's generic x86-64 release now uses packed floating-point division in those paths. With both runtime changes, the two wider flops took 712 and 933 ms per iteration at 16 sweeps. The two-size single-raised turn went from 18.9 to 14.2 ms per iteration at 64 sweeps. Both reported best-response values and the root strategy remained identical at the matched iteration counts. [Regret matching implementation](../vendor/postflop-engine/src/cfr.rs)

The updated command-line solver reached 0.5% pot in **25.33 seconds** and 0.1% in **54.73 seconds** on the one-size three-bet flop. It used 304 DCFR iterations and produced the same two best-response values as the earlier 75.59–76.94 second runs. JESolver AVX2 reached 0.1% in 11.66–12.16 seconds on that input. At matched sweep counts the two runtime changes also preserved the root policy and both best-response values on the asymmetric lock and raked lock fixtures. [Earlier times to target](benchmarks.md) · [Lock inputs](fixtures)

## What the CFR+ paper explains

Tammelin's CFR+ updates one player at a time in a vector traversal, clips accumulated regret at zero, and weights the strategy average by `max(t - d, 0)`. The clipping makes more regret entries zero, which can help compression. Its reported speedups compare against vanilla CFR. SolverPT defaults to discounted CFR, and it already has an alternating CFR+ mode with a zero-delay linear average. The supplied paper describes the update and motivates compressed storage. The details of the JESolver 1085 implementation come from the binary and runtime tests. [CFR+ paper, Sections 2–4](https://arxiv.org/abs/1407.5042) · [Corrected alternating-update analysis](https://arxiv.org/abs/1810.11542)

At 64 sweeps the built-in CFR+ variant had higher residual exploitability than DCFR on the tested narrow flop and two turns. DCFR was already slightly more accurate than JESolver on the narrow flop at the same sweep count. The principal deficit on this comparison was the cost of a sweep. The previous full solve benchmarks separately show that both convergence and sweep cost can matter near the 0.1% gate. [Time-to-target benchmarks](benchmarks.md#jesolver-is-the-speed-reference-on-this-flop)

Using the paper's delay with SolverPT's existing choice of when to accumulate the strategy reduced the residual at the same 64 sweeps. The delay is an experimental control in the benchmark. It excludes early strategies from the average while regret updates run from the first iteration.

| Strategy average | Three-bet flop | Three-bet turn |
| --- | ---: | ---: |
| CFR+, zero delay | 2.715% | 1.947% |
| CFR+, 16 iterations of delay | 2.099% | 1.497% |
| CFR+, 32 iterations of delay | 2.042% | 1.460% |
| DCFR | 1.647% | 0.951% |

## Reproducing the controls

Run the checked-in UPI fixture on Linux JESolver 1085, set accuracy to zero, set `set_info_freq 64`, and replace the timed solve with `go 64 steps block`. Read `get_all_values` for the stated iteration count, solver time, and exploitability. Repeat with `set_isomorphism 0 0` and `set_compression 0` as separate controls. For the original binary, the reported hot instruction addresses apply to the Linux AVX2 build. [UPI fixture](fixtures/3bet-flop-1.upi) · [JESolver commands](https://jesolver.com/cmdref.html)

Run `cargo build --release --locked --example bench_cfr` and set `RAYON_NUM_THREADS=2`. Invoke `target/release/examples/bench_cfr examples/flop.toml 64 32` for the 32-iteration delay. Pass `0` for the zero-delay variant and `dcfr` for the default algorithm. [Raw timing and accuracy rows](jesolver-runtime-results.csv)

The measured implementation priorities are exact suit reuse and efficient vector kernels for reach propagation and regret updates. Their acceptance tests still need to cover wide cold flops, asymmetric nodelocks, and the two target devices.
