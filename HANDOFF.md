# Handoff

## Current result

- [Signal Routes](research/two-stage-routes.md) adds an early public choice made using private information. The joint LP and full-game audit passed 169 exact equilibria. Its counterexample has zero gain when the routes are forced and a two-point first-player deviation when they are free.
- Its integer full-game audit matched the fractional reference on 768 cases, including 384 with nonzero gains. At eight signals per route and 32 types per setup, the median audit fell from 7.96 ms to 0.95 ms for equilibrium profiles. [Proof and measurements](research/two-stage-routes.md#faster-full-game-audit)

Signal Switch is an offline game played for fictional points. Both players have private information and choose between two labels simultaneously. The first player knows a setup and a type. The second player knows a signal. A root lock fixes the setup probability, and downstream decisions can also have fixed mixtures.

- Start with [many-private-signals.md](research/many-private-signals.md). It links the proofs, runnable commands, and raw CSVs for the direct oracle, prepared schedules, exact audit, and on-demand solver. Run `python3 proto/signal_switch_online.py check` in a Python environment with NumPy and SciPy. Use `query` to see exact probabilities and set locks.
- The on-demand solver answers a requested prior, then caches the nearby priors it can certify. At 16 signals and 16 types per setup, it took 16.01 ms to answer the first nearby query. Across 48 nearby edits it used a median two optimizer solves and 45.92 ms total, down from 568.77 ms for direct re-solves. A cache hit took 295 µs including the exact audit. [measured@AMD EPYC 9V74, 1 vCPU]
- The integer audit agreed with the fractional reference on 2,048 profiles, including 1,024 with nonzero gains. At 16 signals it sped up equilibrium checks from 3.16 ms to 0.17 ms. The on-demand benchmark verified all 2,160 queries with both auditors. [Proof and measurements](research/many-private-signals.md#faster-exact-audit)
- Earlier methods are retained in [two-private-signals.md](research/two-private-signals.md) and [policy-schedules.md](research/policy-schedules.md). The original literature survey is in [stage0.md](research/stage0.md).

## Pick up here

- Test a prior interval cache that can change the first player's public route probabilities. Audit complete strategies at both endpoints and in the interior.
- Accuracy is mean exact best-response gain with the declared locks. Current measurements cover single-stage, single-mode games on one cloud CPU. Locks define a new mode and require a new cache. Worst-case reconstruction and target hardware timings remain open.
- Push each validated milestone to `main` in `yoniker/SolverPT`.
