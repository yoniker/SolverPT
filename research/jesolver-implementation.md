# How JESolver 1085 works

This reference describes the public tree interface, the machine-code kernels traced in the Free 1085 release, and the behavior reproduced by the included probes. The same author published CFR+, which supplies an algorithmic reference. The release's complete regret recurrence, average-strategy schedule, and storage codec remain unrecovered.

## Builds and inputs

| Build | SHA-256 |
| --- | --- |
| Linux Free 1085 AVX2 | `73ff26daf32098d92962b40d1e49215a385b6c0d857acc82c0e8b34b6f1a2a89` |
| Linux Free 1085 AVX-512 | `b24670ac49a5c380d3b47f347cc2d6fcb1ff0aaa2129845525878a11db549ef4` |
| Supplied Windows Free 1085 AVX2 | `bc6c3d622fe3ef4b87d9fd344976dfd2c50af74c088d6377da1eecc423c825f9` |

The Linux executables link TBB and its allocator and expose a configurable thread count. The AVX2 binaries inspected here lack named internal routines in their ordinary symbol tables. [Official Linux distribution](https://jesolver.com/download/free/linux/) · [Runtime profile](jesolver-runtime.md)

The UPI session supplies the starting board, pot, effective stack, each player's range, and the betting lines. `show_hand_order` defines the slot order for the 1,326 possible hole-card pairs. Range and action-strategy rows use that order. The program reports action rows in the same order as `show_children` at the corresponding public node. A line lists cumulative commitments, so a reply with a call on the river can use a `c` path token even when the initial betting command used two equal chip amounts. [JESolver command reference](https://jesolver.com/cmdref.html) · [Matched betting lines](fixtures/3bet-flop-1.upi)

`build_tree` builds the requested game. A fixed number of sweeps can be requested with `go n steps block` when the accuracy stop is disabled. `calc_results` computes and publishes fresh EV and maximum-exploit values. On the rake-free river trace, the reported exploitability in chips agrees with half of the sum of the two maximum-exploit gains, up to differences in printed floating-point precision:

$$
X=\frac{(\mathrm{MES}_{\mathrm{OOP}}-\mathrm{EV}_{\mathrm{OOP}})+(\mathrm{MES}_{\mathrm{IP}}-\mathrm{EV}_{\mathrm{IP}})}{2}.
$$

Divide by the starting pot to compare a fractional target. [River trace](jesolver-river-trace.csv)

## Suit reuse and the meaning of a lock

We examined the `Qs Jh 2h` three-bet flop with the same betting lines and ranges used in the speed benchmark. After two checks, `show_children` listed all 49 physical turn cards with reuse on and off. Both `9c` and `9d` appeared as distinct paths. With these suit-symmetric ranges, turning reuse off increased an AVX2 fast-mode sweep from 36–39 ms to 63 ms and peak reported memory from 63 MB to 100 MB. [Matched controls](jesolver-runtime-results.csv)

To test what those paths represent internally, we edited only the `9c` decision. We set A♣K♣ to shove and every other hand to check, then issued `lock_node` at `r:0:c:c:9c`. With reuse enabled, both paths reported `LOCKED`. On `9d`, A♦K♦ shoved and A♣K♣ checked. This is direct evidence of a shared strategy with suit remapping. With reuse disabled, `9d` stayed unlocked with the initial one-third chance for each action. [Lock trace](jesolver-lock-trace.csv)

Changing just A♣K♣'s root weight from 1 to 0.5 made the club/diamond ranges asymmetric. In this test, `build_tree` required suit reuse to be disabled and identified the two inconsistent combo weights. Independent club and diamond locks in SolverPT therefore need an exact solve on a tree whose reuse respects the entire lock configuration. [Lock trace](jesolver-lock-trace.csv)

## Packed reach propagation

The Linux AVX2 profile sampled the two-row loop at virtual address `0x4dde00` and the three-row loop at `0x4de390` during the matched flop solve. The loop reads eight unsigned 16-bit entries per row, widens them to integers and converts them to floating point. An eight-float vector supplies the incoming reach $r$. For a lane with nonzero denominator, the observed arithmetic is:

| Rows | Divisions | Output reach |
| --- | --- | --- |
| Two | $p=x/(x+y)$ | $rp$, $r(1-p)$ |
| Three | $s=x+y+z$, $p=x/s$, $q=y/s$ | $rp$, $rq$, $r(1-(p+q))$ |

The instructions use floating-point vector addition, division, blending, multiplication, and stores. The zero-denominator path selects weights supplied to the loop and uses the same remainder for the last row. The loop also ORs the produced lane bits across blocks. Another sampled block near `0x46c1d9` operates on packed word vectors and uses word comparisons and vector tests before converting some values to floats for multiply-add arithmetic. These observations establish the packed normalization and reach propagation path. They leave the exact identity of each stored array and the full packing format open. [Binary profiling and build controls](jesolver-runtime.md)

The documented compression choices are none, low, medium, high, max, fast, and automatic selection. The one-size flop used 63 MB reported peak in fast mode and 86 MB uncompressed in the fixed-sweep AVX2 test with reuse enabled. These measurements establish the size and time effect of the selected modes for that input. [Compression commands](https://jesolver.com/cmdref.html) · [Measurements](jesolver-runtime-results.csv)

## What the first iterations establish

The river probe uses `Qs Jh 2h 9c Ad` and a 1,000-chip pot. OOP has equal weights on A♠A♥ and 7♣6♣. IP has K♥K♦. OOP can bet 500 or check through. IP can call or fold facing the bet. Fresh builds with an exact step cap return these `show_strategy` frequencies. The two requested compression settings produced the same trace on this diagnostic.

| Completed sweeps | A♠A♥ bets | 7♣6♣ bets | K♥K♦ calls |
| --- | ---: | ---: | ---: |
| 0 | 0.5 | 0.5 | 0.5 |
| 1 | 1 | 0 | 1 |
| 2 | 1 | 1 | 0 |
| 3 | 1 | 0.596435 | 0.919200 |
| 4 | 1 | 0.273875 | 1 |
| 8 | 1 | 0.586498 | 0.615619 |

For this diagnostic, consider undiscounted clipped regret matching with the current strategy reported after each pair of player updates. An OOP-first pass would make the bluff bet on sweep one because it beats checking by 250 chips against the initial half-call policy. IP-first produces the first observed row. In the second IP-first sweep, the prior 250 call regret persists and folding gains 500 regret against the all-value betting range. The current strategy would call one-third and the subsequent OOP update would bluff two-thirds. JESolver displayed zero call and a full bluff at sweep two. The visible sequence distinguishes it from those direct reproductions of the published rule. Hidden prediction, reweighting, and the policy readout remain open identification questions. [Raw first-iteration trace](jesolver-river-trace.csv) · [Published CFR+ algorithm](https://arxiv.org/abs/1407.5042)

## Reproduce the evidence

Run the two probes against the Linux AVX2 executable or a local launcher that accepts the same arguments and forwards standard input. Each emits a compact CSV rather than the full 1,326-column strategy replies.

```sh
python3 research/probe_jesolver.py /path/to/jesolver_free_avx2_1085 river
python3 research/probe_jesolver.py /path/to/jesolver_free_avx2_1085 locks
objdump -d -M intel --start-address=0x4ddd80 --stop-address=0x4de0ad /path/to/jesolver_free_avx2_1085
```

The benchmark and probes use Free 1085 on Linux. Version-specific findings are tied to the checksums above. The full solver recurrence, compressed update parameters, and internal construction and scheduling data structures are still open.
