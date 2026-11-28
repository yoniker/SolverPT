# Matched heads-up Hold’em benchmarks

## JESolver is the speed reference on this flop

JESolver Free 1085 is the fastest engine measured here to 0.1% on the one-size `Qs Jh 2h` three-bet flop. The run used a current pot of 18 BB, 91 BB behind, identical weighted ranges, and 63 explicit betting lines. Its 132,896 logical decisions match SolverPT’s count. Two AVX2 fast-compression runs finished cold in 11.66–12.16 seconds. [Replayable JESolver input](fixtures/3bet-flop-1.upi) · [Official Linux build 1085](https://jesolver.com/download/free/linux/)

| Engine and mode | 0.5% checkpoint (s) | 0.3% checkpoint (s) | Cold time to 0.1% (s) | Final % pot | Iterations | Peak memory |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| JESolver AVX2, fast compression | 4.87–5.17 | 6.18–6.54 | **11.66–12.16** | 0.094–0.097 | 272 | 64–65 MB |
| JESolver AVX2, uncompressed | 5.37 | 6.23 | 12.81 | 0.091 | 256 | 86 MB |
| JESolver AVX-512, fast compression | 4.29 | 5.50 | **10.33** | 0.095 | 272 | 64 MB |
| JESolver AVX-512, uncompressed | 4.42 | 5.08 | 10.65 | 0.091 | 256 | 86 MB |
| Inariba’s native open-source engine, f32 | 9.70 | 12.39 | 24.21 | 0.098 | 352 | 106 MiB |
| SolverPT DCFR, f32 | 34.55–35.19 | 45.25 | 75.59–76.94 | 0.100 | 304 | 203 MiB |
| SolverPT HS-DCFR(30), f32 | 40.92 | 46.91 | 56.85 | 0.100 | 224 | 203 MiB |

JESolver’s intermediate times are engine-reported solver checkpoints. Cold times include process startup, tree setup, solving, and the final result. SolverPT and the open-source reference report wall time inside their native processes from setup through the audit. JESolver memory is its reported peak working set in MB. The Rust engines report Linux peak RSS in MiB. The measurements ran sequentially on an AMD EPYC 9V74 with a two-vCPU quota, two workers per engine, and 8 GiB cgroup memory. [Raw timings](timings.csv)

JESolver ran 272 iterations in 11.44–11.92 solver seconds, about 42–44 ms per iteration with its reporting overhead. SolverPT's 20-second run spent about 237 ms per training iteration after subtracting setup and audits. That is roughly a 5.4× per-iteration difference. AVX-512 and compact storage both helped on this host, and most of the observed gap remains after accounting for those two controls. The vendor’s fast mode used roughly 25% less reported peak memory than its uncompressed mode. Timing differences between compression settings are based on single trials per setting apart from the repeated AVX2 fast run.

## Workload coverage

The suite crossed two range profiles, three starting streets, and one or two ordinary bet sizes. Each menu also offered legal all-ins, including all-in raises. The one-size menu used 66% pot. The two-size menu used 33% and 75%. The same inputs were fed to each engine, with SolverPT’s exact cent-chip action paths exported to JESolver’s UPI. Ordinary sizes that collapsed into an all-in were matched in the other engines. We verified the Rust engines’ public action menus and terminal paths on each betting line and reconciled 24 extra or missing actions on the two-size three-bet flop before timing it. [Raw timings](timings.csv)

| Profile | Pot / effective behind | OOP weights | IP weights |
| --- | --- | --- | --- |
| Three-bet pot | 18 / 91 BB | `TT+,AJs+,KQs,AQo+` | `99+,AJs+,AQo+,KJs` |
| Single-raised pot | 6 / 97 BB | `22-JJ,A2s-AJs,K5s-KQs,Q8s-QJs,J8s-JTs,T8s-T9s,97s-98s,86s-87s,76s,65s,54s,ATo-AQo,KJo-KQo,QJo` | `22+,A2s+,K7s+,Q9s+,J9s+,T8s+,98s,87s,76s,65s,54s,A8o+,KTo+,QTo+,JTo` |

Boards start on `Qs Jh 2h`, `Qs Jh 2h 9c`, or `Qs Jh 2h 9c Ad`. Rake is zero. JESolver Free includes one demo flop, which is this one. We checked its reported four- and five-card root boards and the actions offered there. Its `node_count` output on those starts scales schematic turn and river decisions by the counts of prior runouts. The flop decision counts are directly comparable. [JESolver Free scope](https://jeskola.net/jesolver_beta/) · [UPI command reference](https://jesolver.com/cmdref.html)

- On the four turns, JESolver reached 0.1% in 0.29–2.42 s cold. The open-source baseline took 0.34–4.56 s. SolverPT reached it in three of four turn cases, and stopped at 0.168% on the two-size single-raised turn after 500 iterations and 10.50 s.
- On the two-size three-bet flop, JESolver was at 0.943% after 20.80 s and SolverPT was at 19.46% after 20.65 s. The aligned open-source run reached 0.463% in 45.41 s.
- On the wider one-size single-raised flop, JESolver was at 1.13% after 20.50 s and SolverPT was at 40.69% after 21.82 s. For the two-size version, SolverPT estimated a 3,779 MiB f32 allocation and hit the configured 2,048 MiB guard. The open-source runner’s estimated allocation also exceeded its guard. JESolver finished the timed run at 28.09%, reporting 765 MB peak.
- All four river spots reached 0.1% with all three engines. The tested trees are small enough that process startup and audit frequency materially affect subsecond comparisons.

## Schedule and lock experiments

We used the 2026 paper’s linear schedule exponents, setting the planned horizon to 500 iterations and testing the displayed average with SolverPT’s full-tree audit. HS-DCFR(30) reduced iterations on the narrow flop from 304 to 224. It passed 0.5% about six seconds later than DCFR on that spot, took about 2.2× as long to finish the narrow turn, and finished the wider one-size turn in 3.06 s versus 3.27 s. On the wider flop, the first 14 iterations left 86.15% residual, compared with 40.69% for DCFR, after about 21 seconds. HS-DCFR(15) took 79.58 s to finish the narrow flop. DCFR is the default given the mixed results. [Schedule paper](https://naifeng.github.io/assets/pdf/AAAI_2026_HS.pdf) · [Raw timings](timings.csv)

The lock trace first froze OOP to all-in on the `Ad` river after a checked-through turn. It then added a root lock to all-in and removed both locks. The prior profile failed the reuse check on each edit, so the measurements include fresh iterations on the retained game tree.

| One-size turn | DCFR late edit | HS-DCFR(30) late edit | DCFR both locks | HS-DCFR(30) both locks |
| --- | ---: | ---: | ---: | ---: |
| Three-bet pot | 549 ms | 705 ms | 47 ms | 10 ms |
| Single-raised pot | 2,870 ms | 1,531 ms | 194 ms | 33 ms |

Every edit in this trace finished with full-tree exploitability below 0.1%. The root lock strongly reduces reachable decisions, so its time represents this specific constrained game. Arbitrary early and later locks on a broad flop still need testing.

## Published commercial results

Tammelin’s 2020 JESolver Pro comparison reports 8.3× over PioSOLVER on an i7-7800X and 16.6× on a 48-core Xeon with a five-size tree. PioSOLVER reports 7.8 GB for one 100 BB two-size configuration. These are valuable comparison points with their own versions, trees, and hardware. [JESolver logs and input](https://jeskola.net/jesolver_beta/newbench.html) · [PioSOLVER technical details](https://piosolver.com/docs/technical_details/)

Inariba’s published six-thread `3betpotFAST` test on a Ryzen 7 3700X reached 0.1% in 44.4 s with f32 Desktop Postflop, 60.1 s with PioSOLVER Free’s CFR mode, 67.7 s with GTO+ 1.5.0, and 71.9 s with f32 WASM Postflop in Chrome 108. That published preset is separate from the exported tree used in our native runs. [Native and browser comparison](https://github.com/b-inary/wasm-postflop#comparison)

GTO Wizard’s 2023 article reports 1 s at 0.11% on a particular 100 BB single-raised flop using two cores and 8 GB. Its 2026 update reports 1.2 s for an automatic-size 100 BB example and an average Nash distance of 0.108% over 900 flop tests. The update follows the 2025 move to quantal response equilibrium. The time and the average refer to different reported measurements. The fastest result in this report verified to 0.1% on the same fixed-size tree is our local JESolver run. A record for arbitrary spots at 0.1% with the stipulated whole-tree audit on the MacBook or Pixel remains unestablished. [GTO Wizard benchmark](https://blog.gtowizard.com/gto-wizard-ai-benchmarks/) · [2026 update](https://blog.gtowizard.com/preflop-icm-solving/)

## Reproduction

Use SolverPT’s included three-bet flop. For the same configuration with the other schedules, set `solve.algorithm` to `"hs_dcfr15"` or `"hs_dcfr30"`, with `max_iterations = 500` as the planned horizon. Intermediate milestones in the report are the first checked times at 0.5%, 0.3%, and 0.1%. [Flop configuration](../examples/flop.toml)

```sh
cargo build --release --locked
RAYON_NUM_THREADS=2 target/release/solverpt solve examples/flop.toml --require-target
```

Feed the included UPI script to the official Linux package’s AVX2 build. It requests two workers, suit equivalence, and 0.1% accuracy. For the control, change `set_compression 5` to `set_compression 0`. The script uses cents of a BB. Compare `Exploitable for` divided by starting pot and multiplied by 100. The reported `go` time and external cold wall time are both retained. [UPI script](fixtures/3bet-flop-1.upi)

The separate open-source baseline uses postflop-solver revision 9d1509f with Rayon and uses f32 arrays. Three explicit raw-pointer borrows in the local checkout satisfy Rust 1.100’s lint. The runner uses `PostFlopGame::with_config`, `allocate_memory(false)`, alternating `solve_step`, and `compute_exploitability`. The two baseline EVs are centered around half the pot, so the last function returns their mean best-response gain in the same convention. Its audit cadence was 1, 2, 4, 8, and then every 8 iterations. The 12-case suite uses budgeted stops. An empty milestone in the CSV means it was never observed at an audit checkpoint before stopping. [Pinned source revision](https://github.com/b-inary/postflop-solver/tree/9d1509fe5077d019825f833eed04b16d342dfda1)
