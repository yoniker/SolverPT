# Feasibility of a five-second full-tree solve

## The measured gap

On the one-size 100 BB three-bet flop, SolverPT reached 0.5% in 34.55–35.19 s and 0.1% in 75.59–76.94 s. JESolver Free 1085 reached 0.5% at a 4.87–5.17 s solver checkpoint and 0.1% in 11.66–12.16 s cold with AVX2 fast compression. These are the same configured betting and range inputs on an EPYC 9V74 with two workers. JESolver reached its target at 272 reported iterations, and SolverPT at 304. The cold speed difference is about 6–6.6×, with a larger difference in the cost per sweep than in the number of sweeps. [Matched runs](benchmarks.md)

A capped, instrumented SolverPT run on this spot spent 2.32 of 20.37 seconds in full-tree audits. The instrumented full run spent 7.07 of 76.94 seconds in audits. Removing every audit would save about 9–11% of elapsed time. The output needs a final audit. JESolver’s best observed AVX2 run still needs about 2.4× more speed at both checkpoints to make the time gates on this host. Moving from one to two bet sizes raised the decision count from 132,896 to 558,024 on the same board and ranges. The performance requirement gets harder when automatic sizing builds a wider pilot tree. [Matched runs](benchmarks.md)

## Target hardware and work budget

| Target | Known capacity | Interpretation |
| --- | --- | --- |
| MacBookPro11,4 | The reference configuration uses an i7-4770HQ, four cores, AVX2, and 16 GB DDR3L. Intel lists 25.6 GB/s peak memory bandwidth. | Sustained kernel throughput requires a measurement on the MacBook. The AVX-512 JESolver results apply to the EPYC host. [Apple](https://support.apple.com/en-us/111955) · [Intel](https://www.intel.com/content/www/us/en/products/sku/83505/intel-core-i74770hq-processor-6m-cache-up-to-3-40-ghz/specifications.html) |
| Pixel 9a | Tensor G4 and 8 GB physical RAM. | Available process memory and sustained SIMD throughput depend on Android and temperature. Measure the same native build on-device, with both cold and repeated runs. [Google](https://store.google.com/us/product/pixel_9a_specs?hl=en-US) |
| Browser | The open-source baseline has shipped a WASM frontend. Shared-memory workers require cross-origin isolation. | Browser support is a later goal. Native kernels and in-browser runs need separate time and memory measurements. [WASM Postflop](https://github.com/b-inary/wasm-postflop) · [SharedArrayBuffer](https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference/Global_Objects/SharedArrayBuffer) |

The measured SolverPT flop has 140,653,312 bytes of f32 regret and averaging state. If every sweep streamed those arrays through DRAM once for reads and once for writes, 304 sweeps would move about 85.5 GB. That alone would require 17.1 GB/s sustained to finish in five seconds, plus tree, reach, and audit traffic. At the Intel peak it would take at least 3.34 s under that streaming assumption. Cache locality, fewer sweeps, fewer stored entries, and lower precision can change the traffic. This is a conditional budget for one algorithm and tree.

The current Linux executable uses 1.94 MiB on disk. Persisting even one 140.7 MB full f32 training state per flop would exhaust 1 GB after seven such spots. This is one reason to investigate compact on-demand continuations and reusable payoff structure instead of storing dense policies for many range and stack combinations. [Initial measurements](holdem-evidence.md#measurements)

## A measured all-in payoff prototype

After a called flop all-in, neither player can act again. For each compatible pair of private hands, the cache stores the signed win count minus loss count across the 990 legal unordered runouts. In a rake-free heads-up pot, a tie contributes zero and the payoff for a win or loss is half the matched pot. A matrix-vector multiplication against the opponent reach gives the same counterfactual values as explicit chance enumeration.

| Actual flop ranges | OOP / IP combos | Matrix | Prepare | Enumerate per reach | Cached per reach |
| --- | ---: | ---: | ---: | ---: | ---: |
| Three-bet pot | 58 / 64 | 7,424 B | 6.58–7.14 ms | 1.78–1.87 ms | 0.00254–0.00271 ms |
| Single-raised pot | 233 / 299 | 139,334 B | 100.62–111.03 ms | 7.97–8.55 ms | 0.05649–0.05767 ms |

The largest difference across 64 opponent reach vectors was 0.000064 chips per unit of opponent reach. Matrix preparation amortized after four and thirteen to fourteen repeated evaluations respectively. These timings measure one OOP payoff vector at the root all-in continuation, with the compiled game in memory. The corresponding one-size trees contain 37,828 chance descendants below early all-in calls. Integrating the payoff cache into both training and audits is the experiment needed to determine its full-solve gain.

```sh
cargo run --release --locked --example bench_allin -- examples/flop.toml
cargo run --release --locked --example bench_allin -- research/fixtures/srp-flop-1.toml
```

## Research directions

| Direction | First experiment and acceptance check |
| --- | --- |
| Share exactly equivalent deal work | For suit-invariant ranges on `Qs Jh 2h`, swapping clubs and diamonds preserves the game. Of the 49×48 physical ordered runouts, 23×22 are fixed by the swap, giving $(2352+506)/2=1429$ orbits. This is a 1.65× reduction in runout states before measuring whole-solve speed. A monotone flop with three interchangeable suits has 675 orbits, and a distinct-rank rainbow flop can have all 2,352. Canonicalize the board and remap combo vectors in the same traversal. Split orbits when locks break symmetry. Match full-tree audits and combo distributions against the enumerated engine. [Reference implementation](https://github.com/b-inary/postflop-solver/blob/9d1509fe5077d019825f833eed04b16d342dfda1/src/card.rs#L247) |
| Reuse all-in payoffs and reduce branching overhead | The payoff comparison above supports reusing the operator after multiple calls. Measure its full-solve impact and keep the rank-ordered evaluator available where matrix memory or cold setup costs more than it saves. For broader cases, a compact public betting skeleton can also reduce repeated allocation and improve contiguous SIMD loads. [Sparse payoff structure](https://arxiv.org/abs/2112.03804) |
| Find faster convergence without trusting old values | Use a fixed prospective schedule horizon and test time to the same exact thresholds. For edits, measure accepted reuse, a fresh solve on the compiled tree, and a warm update seeded from the old strategy. Include early locks, later suit-specific locks, and an edit that opens an earlier deviation. Every reported profile must clear the edited root audit. [Discount schedules](https://naifeng.github.io/assets/pdf/AAAI_2026_HS.pdf) · [Safe resolving](https://papers.nips.cc/paper_files/paper/2017/hash/7fe1f8abaad094e0b5cb1b01d712f708-Abstract.html) |
| Bound continuation error before deploying depth limits | If approximate payoffs differ from true payoffs by at most $\delta$ for every pair of feasible strategies, each of the two best-response extrema changes by at most $\delta$. The true mean gap is therefore at most the approximate mean gap plus $\delta$. A useful test would demonstrate that bound with compatible locks on real turn-to-river games and then audit the assembled profile from the flop. Broad accuracy needs a bound or audit that still applies when the user changes the lock. [DeepStack supplement](https://johanson.ca/publications/poker/2017-science-deepstack/2017-science-deepstack-supplement.pdf) |

The next implementation target is to reduce exact work per sweep. Suit-aware deal reuse and all-in payoff reuse address the measured time directly and preserve the existing payoff rules. Compare them on the measured narrow flop, a wider single-raised flop, and an asymmetrically locked spot. The acceptance threshold remains the full-tree exploitability of the output on the two reference devices.
