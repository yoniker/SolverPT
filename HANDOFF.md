# Handoff

## Current result

Signal Routes is an offline game played for fictional points. The first player chooses a public route using private information, then both choose labels. Start with [two-stage-routes.md](research/two-stage-routes.md) for the game, exact proof, commands, and raw data.

- Run `python3 -B proto/signal_routes.py check` for the joint solver and independent exact best responses. The counterexample passes both conditional checks when routes are forced. In the full game the first player gains two points by changing routes.
- Run `python3 -B proto/signal_routes_online.py check` for certified reuse across prior edits and tests of changes to all three kinds of locks. The `query` command displays both players' exact probabilities. Lock edits construct a fresh game and cache.
- On the locked eight-signal, 16-type benchmark, 32 nearby edits fell from 332.07 ms to 71.92 ms with reuse. The wide sweep rose from 322.35 ms to 410.91 ms. Both methods matched all 768 benchmark values with zero exploitability, including 385 cached profiles that changed route probabilities. [measured@AMD EPYC 9V74, 1 vCPU]
- Earlier one-stage results are in [many-private-signals.md](research/many-private-signals.md), [two-private-signals.md](research/two-private-signals.md), and [policy-schedules.md](research/policy-schedules.md). The original literature survey is in [stage0.md](research/stage0.md).

## Pick up here

- Test a fictional two-stage game where both players can change early public actions. Build full-game deviations that consider each alternative continuation. Use the current counterexample to guard against treating the shown route distribution as fixed.
- Accuracy is mean exact best-response gain under the declared locks. Current measurements cover a single offline mode with one early public action. Worst-case reconstruction, repeated lock-edit timing, and target hardware remain open.
- Push each validated milestone to `main` in `yoniker/SolverPT`.
