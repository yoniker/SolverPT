# SolverPT

Build a fast, low-memory **heads-up no-limit Texas Hold’em cash-game solver** for postflop spots up to 100 big blinds effective.

The research goal is a new algorithm that materially outperforms established solvers on speed and accuracy on matched workloads.

Given a board, both players’ ranges, the pot, effective stacks, and betting sizes, compute equilibrium strategies across the remaining streets. Let the user fix action probabilities at any decision in the tree and re-solve with those nodelocks in place. Report exploitability as the mean gain available to the two players’ best responses across the full tree, expressed as a percentage of the starting pot.

## Acceptance targets

- Reach at most **0.5% pot exploitability within 2 seconds** and **0.1% within 5 seconds**, for an initial solve and after nodelocks, on a **MacBookPro11,4** and a **Pixel 9a**.
- Support one or two bet or raise sizes plus all-in per decision. Include automatic size selection in the solve budget when requested.
- Use at most **1 GB of storage** and fit in the Pixel 9a’s available RAM. Record actual time, exploitability, and peak memory on each target device.

Algorithm research, implementation, and benchmarks should directly advance this solver. Quantitative explanations and comparisons for learners are secondary goals. They must preserve audited strategy accuracy and the solve and lock-edit budgets.

## Run the solver

Use Rust 1.87 or newer.

```sh
cargo build --release --locked
target/release/solverpt solve examples/river.toml --require-target
target/release/solverpt solve examples/turn.toml --line 'check,check,Ad'
target/release/solverpt solve examples/auto-river.toml
```

The JSON result includes the acting player's combo probabilities, the full-tree exploitability of that profile, when it first passed each target, and the reason training stopped. `--require-target` exits with status 1 when the requested accuracy is missed. A path can end at a decision, deal, fold, or showdown. `--combo AhKh` shows one combination at a decision.

## Define a spot

Copy an example and supply a three-, four-, or five-card `board`, `oop_range`, `ip_range`, `starting_pot`, and `effective_stack` behind. `big_blind` defaults to 1 and `chip_unit` to 0.01. For example, `"TT+,AJs+,AcKd,A5s:0.5"` describes a weighted range.

| TOML entry | Meaning |
| --- | --- |
| `betting.bets` | Opening bet sizes as percentages of the pot. Defaults to `[50]`. |
| `betting.raises` | Raise increments as percentages of the pot after calling. Defaults to `[]`. |
| `betting.all_in` | Add an all-in option when legal. Defaults to true. |
| `betting.raise_cap` | Optional limit on raises per street for a smaller betting tree. |
| `betting.sizings` | Optional replacement table by seat, street, and context, such as `betting.sizings.oop.river.bet` with `percents = [33, 75]` and `allin = true`. Omitted contexts in a replacement table offer only passive actions. |
| `rake.percent`, `rake.cap` | Optional rake on the matched pot and its cap in chips. The default is a rake-free game. |
| `solve.target_pct_pot`, `solve.max_iterations` | The target exploitability and iteration ceiling, defaulting to 0.1 and 500. |
| `solve.algorithm` | `"dcfr"` for Discounted CFR (the default), `"cfr_plus"` for CFR+ with linear averaging, or `"hs_dcfr15"` and `"hs_dcfr30"` for experimental hyperparameter schedules. |
| `solve.audit_every`, `solve.time_limit_ms` | Maximum number of iterations between audits and an optional time budget checked between iterations. Tree construction, an iteration, and its audit can overrun the budget. |
| `solve.memory`, `solve.memory_budget_mib` | `"f32"` or compressed `"i16"` regret and strategy storage and an estimated allocation budget. |

Bet sizes are rounded to the chip unit and bounded by the big blind and effective stack. Raises observe the previous raise increment. The tree accounts for card removal, fold returns, split pots, and every legal runout.

### Automatic bet sizing

An `[auto]` table takes `candidates` in pot percentages, `keep` of 1 or 2, and `pilot_iterations`. Set `include_raises = true` to select raise sizes too. The solver compares candidate menus at each decision using counterfactual action values from a pilot strategy, retains the best-scoring menu, and solves and audits the resulting tree. The timing includes the pilot solve and selection. See [auto-river.toml](examples/auto-river.toml).

### Nodelocks and strategy inspection

`bet:5` and `raise:16` name the total amount the acting player has put in on that street. Paths use the action tokens printed by the solver and exact cards at deal nodes. An empty path names the root.

```sh
target/release/solverpt session examples/river.toml
```

Send one JSON object per line.

```jsonl
{"command":"node","line":"bet:5"}
{"command":"set_lock","lock":{"line":"bet:5","frequencies":{"fold":0.25,"call":0.75},"combos":{"ThTd":{"call":1}}}}
{"command":"node","line":"bet:5","combo":"ThTd"}
{"command":"remove_lock","line":"bet:5"}
{"command":"quit"}
```

Use `replace_locks` with a `locks` array to change multiple decisions together. The same lock definitions can go in `[[locks]]` in the spot file. A combo override replaces its default distribution. If the lock omits a default, provide a distribution for every live combo. Each distribution must sum to 1.

The session retains the compiled tree across edits. It audits the existing strategy with the new locks applied, reuses it when it meets the target, and trains afresh on the same tree when further optimization is needed. Best responses can change every unlocked decision, including earlier actions that lead to branches with zero reach in the displayed strategy.

## Verification and evidence

```sh
cargo test --locked
```

The solver uses a vendored MIT-licensed poker engine for range vectors, hand evaluation, discounted regret minimization, and best-response walks. SolverPT adds the spot and session workflow, sizing selection, and full-tree checks after lock edits. [Engine provenance](vendor/postflop-engine/README.md)

The river, turn, and flop examples reached 0.1% pot on the cloud CPU. The current SolverPT DCFR build finished the matched flop in 54.73 seconds after changes to payoff evaluation and regret matching. JESolver Free 1085 took 11.66–12.16 seconds with AVX2. Measurements on the target Mac and Pixel are open. [Matched benchmarks](research/benchmarks.md) · [Runtime comparison](research/jesolver-runtime.md)

## Research

- [How JESolver 1085 works](research/jesolver-implementation.md)
- [Exact suit reuse and independent nodelocks](research/suit-reuse.md)
- [JESolver binary and runtime comparison](research/jesolver-runtime.md)
- [Solver design for speed, nodelocks, explanations, and teaching](research/solver-design.md)
- [Algorithms and solver implementations](research/landscape.md)
- [Work budget and research directions](research/feasibility.md)
- [Review of the supplied papers and binaries](research/holdem-evidence.md)
