# Handoff

## Current result

- Start with [design-assessment.md](research/design-assessment.md) for the implications for larger solvers and the limits of the evidence. Signal Relay is a non-wagering exact reference where either player can change an earlier public action. Freezing those actions hid a two-point deviation for each player.
- The cold scaling run grew the same game to 64 private types per player and about 62,000 payoff entries. Build and solve took 4.07–5.75 seconds, compared with 22–23 ms for the full-game audit alone. The reference is useful for correctness. Its cold performance needs work at larger sizes. [measured@AMD EPYC 9V74, 1 vCPU]
- Both early and later lock changes can reuse a certified strategy when one selected lock varies and the rest of the game stays fixed. Across 864 early-lock and 384 later-lock benchmark queries, all results matched the direct solution value and had zero exact exploitability. The timing advantage varied with the edit trace. [Proofs, commands, and raw data](research/sequence-form-relay.md)
- The earlier studies are linked from [two-stage-routes.md](research/two-stage-routes.md) and [many-private-signals.md](research/many-private-signals.md). The original survey is in [stage0.md](research/stage0.md).

## Pick up here

- Use the existing small cases as regressions. For further performance work, evaluate a plausible non-wagering solver component on a larger fixed workload. Profile cold optimization and certificate reconstruction before adding more caching or audit work.
- Accuracy is mean exact best-response gain under the declared locks. The current data come from one cloud CPU and a fixed public decision structure. They provide no full-size or target-device performance claim.
- Push each validated milestone to `main` in `yoniker/SolverPT`.
