# Handoff

## Current result

Signal Switch is an offline game played for fictional points. In the current version both players have private information. The first player knows a setup and a type. The second player knows a bit. The setup probability is fixed by a root lock, and downstream strategies can also be locked.

- Read [two-private-signals.md](research/two-private-signals.md) for the exact reference, faster line sweep, strategy reconstruction, audit proof, and build commands. The CLI is `proto/signal_switch_two_signals.cpp`. Run `check` before benchmarking changes.
- On 128 types per setup with two free opponent probabilities, 24,061 candidate vertices became a median 118.5 strategy intervals. Setup fell from 15.4 ms for exhaustive enumeration to 4.69 ms for the sweep and envelope. Recovering both strategies and running the exact audit took 6.53 µs per query. All 92,160 benchmark queries had zero exact exploitability. [measured@AMD EPYC 9V74, 1 vCPU]
- The earlier one-probability solver uses a faster payoff-summary check. Its proof, measurements, and raw CSV remain linked from [policy-schedules.md](research/policy-schedules.md). The original literature survey is in [stage0.md](research/stage0.md).

## Pick up here

- Use the same seeded benchmark to test pruning within each swept line before constructing the global envelope. Match the reference values and both best responses before comparing time and candidate counts.
- Accuracy means the mean of both exact best-response gains with all declared locks enforced. All measurements here are for synthetic offline games on one cloud CPU. Target hardware timings remain open.
- Push each validated milestone to `main` in `yoniker/SolverPT`.
