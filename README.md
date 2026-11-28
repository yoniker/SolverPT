# SolverPT

Build a fast, low-memory **heads-up no-limit Texas Hold’em cash-game solver** for postflop spots up to 100 big blinds effective.

Given a board, both players’ ranges, the pot, effective stacks, and betting sizes, compute equilibrium strategies across the remaining streets. Let the user fix action probabilities at any decision in the tree and re-solve with those nodelocks in place. Report exploitability as the mean gain available to the two players’ best responses across the full tree, expressed as a percentage of the starting pot.

## Acceptance targets

- Reach at most **0.5% pot exploitability within 2 seconds** and **0.1% within 5 seconds**, for an initial solve and after nodelocks, on a **MacBookPro11,4** and a **Pixel 9a**.
- Support one or two bet or raise sizes plus all-in per decision. Include automatic size selection in the solve budget when requested.
- Use at most **1 GB of storage** and fit in the Pixel 9a’s available RAM. Record actual time, exploitability, and peak memory on each target device.

Algorithm research, implementation, and benchmarks should directly advance this solver. Multiway play, deeper stacks, browser deployment, and explanations of strategy choices are later work.
