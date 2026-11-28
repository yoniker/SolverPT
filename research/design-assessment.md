# What transfers to a larger solver

The work produced an exact whole-game reference and two certified lock-update methods for a non-wagering game. It established when certain shortcuts preserve accuracy and measured where the reference runs out of speed. A full-size solver's accuracy, cold latency, and device performance remain unestablished.

## Correctness requirements exposed by the experiments

**A full check must let players change earlier choices.** In the regression case, a checker with the displayed early choices fixed reports zero exploitability. In the original game, each player can gain two points by changing their early choice. The fixed choices trim away the profitable deviations. This mistake applies to any solver that reports a conditional check as a whole-game result. The reference checks both players over the full game and respects only the declared locks. [Regression case and proof](sequence-form-relay.md#game-and-regression-case)

**A cached strategy needs a certificate for the edited game.** A nearby change can preserve the active constraints and let the solver reuse work. It can also cross a boundary where a new best response becomes profitable. The two tested methods prove the permissible interval and solve afresh on a miss. At eight private types, 24 nearby edits to the second player's early lock fell from 406.81 ms to 46.90 ms. For one later lock at four types, 16 nearby edits rose from 115.54 ms to 192.90 ms because 14 still required new solves. The speed benefit depends on the workload. [Early and later lock measurements](sequence-form-relay.md#reuse-after-changing-an-early-lock)

## Cold-solve scaling on the same game

Two fixed seeds per size, with locks. Each run builds a fresh LP, finds a candidate, reconstructs its exact certificate, and independently audits the resulting strategy. The solve column includes that check. The right column times another audit of the same displayed strategy. Data generation and Python imports are outside both timings. All eight cases certified zero exploitability. [measured@AMD EPYC 9V74, 1 vCPU] · [Raw scale results](relay-scale.csv)

| Private types per player | Stored payoff entries | Build and solve, ms | Standalone full audit, ms |
|---:|---:|---:|---:|
| 8 | 972–980 | 16–22 | 0.94–1.06 |
| 16 | 3,885–3,886 | 77–82 | 1.74–1.94 |
| 32 | 15,478–15,546 | 359–587 | 5.54–5.90 |
| 64 | 62,081–62,234 | 4,067–5,748 | 22.31–23.45 |

At the largest tested size the verifier was a small part of elapsed time. Removing its work would still leave this implementation far above a two-second cold budget on the measured workload. This identifies the solve and certificate-reconstruction path as the place to profile for speed. The test measures one implementation and a fixed public decision structure. It gives no lower bound for other algorithms or for returning a specified approximate equilibrium. Peak process RSS was 98,164 KiB in the scale run. Both target devices remain unmeasured. [measured@AMD EPYC 9V74, 1 vCPU]

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 taskset -c 1 python3 -B proto/signal_relay.py scale --sizes 8 16 32 64 --trials 2 --seed 701 --locked
```

## Decision

Use the exact implementation as a correctness reference for non-wagering solver research. Treat lock-cache timings as warm measurements for specified edit traces. A performance claim for a larger solver needs larger workloads with realistic decision depth and branching, including cold solves and edits that invalidate reuse. Report each returned profile's full-game exploitability on that same workload. Additional small variants belong in regression testing once an algorithm for the larger workload is being evaluated.
