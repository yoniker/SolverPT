# Handoff

## Current result

Signal Switch is an offline game played for fictional points. In the current version both players have private information. The first player knows a setup and a type. The second player knows a bit. The setup probability is fixed by a root lock, and downstream strategies can also be locked.

- Read [two-private-signals.md](research/two-private-signals.md) for the exact reference, line sweep, pruning proof, full audit, build commands, and raw CSV links. The CLI is `proto/signal_switch_two_signals.cpp`. It uses the pruned sweep for `solve` and runs both schedules and the reference for `check` and `bench`.
- At 128 types per setup with two free opponent probabilities, median setup was 15.18 ms for exhaustive scoring, 4.86 ms for a full sweep and envelope, and 4.21 ms with pruning. The last retained 118.5 intervals at the median. It recovered and audited both strategies in 6.18 µs per query after lookup. Both schedules matched the reference and had zero exact exploitability on all 92,160 queries per method. [measured@AMD EPYC 9V74, 1 vCPU]
- The earlier one-probability solver uses a faster payoff-summary check. Its proof, measurements, and raw CSV remain linked from [policy-schedules.md](research/policy-schedules.md). The original literature survey is in [stage0.md](research/stage0.md).

## Pick up here

- Add stress cases with nearly parallel crossings and many simultaneous ties. Compare interval counts and the cost of reconstructing both strategies. Keep the full audit as a control for a cached certificate. The current measured family clusters payoff crossings around two setup optima.
- Accuracy means the mean of both exact best-response gains with all declared locks enforced. All measurements here are for synthetic offline games on one cloud CPU. Target hardware timings remain open.
- Push each validated milestone to `main` in `yoniker/SolverPT`.
