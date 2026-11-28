# Handoff

## Current result

Signal Switch is an offline game played for fictional points. Both players have private information. The first player knows a setup and a type. The second player knows a signal. The setup probability is fixed by a root lock, and downstream strategies can also be locked.

- The current experiment replaces explicit intersection enumeration with a linear optimizer and exact rational verification. The reference in `proto/signal_switch_oracle.py` certified 253 cases with up to 16 signals, including locks and stress cases with nearly parallel or coincident payoff lines. [Proof and reproduction](research/many-private-signals.md)
- Read [two-private-signals.md](research/two-private-signals.md) for the exact reference, line sweep, pruning proof, full audit, build commands, and raw CSV links. The CLI is `proto/signal_switch_two_signals.cpp`. It uses the pruned sweep for `solve` and runs both schedules and the reference for `check` and `bench`.
- At 128 types per setup with two free opponent probabilities, median setup was 15.18 ms for exhaustive scoring, 4.86 ms for a full sweep and envelope, and 4.21 ms with pruning. The last retained 118.5 intervals at the median. It recovered and audited both strategies in 6.18 µs per query after lookup. Both schedules matched the reference and had zero exact exploitability on all 92,160 queries per method. [measured@AMD EPYC 9V74, 1 vCPU]
- The earlier one-probability solver uses a faster payoff-summary check. Its proof, measurements, and raw CSV remain linked from [policy-schedules.md](research/policy-schedules.md). The original literature survey is in [stage0.md](research/stage0.md).

## Pick up here

- Compile exact prior intervals using the reference and compare intersection queries with midpoint queries. Measure the number of optimizer calls, preparation time, and warm query costs.
- Accuracy means the mean of both exact best-response gains with all declared locks enforced. All measurements here are for synthetic offline games on one cloud CPU. Target hardware timings remain open.
- Push each validated milestone to `main` in `yoniker/SolverPT`.
