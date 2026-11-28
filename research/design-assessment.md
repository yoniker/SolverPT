# Findings for a larger solver

The retained results concern whole-game verification, certified strategy reuse after a lock edit, and cold-solve scaling. The experiments used a fixed public decision structure in a non-wagering benchmark. A full-size implementation and target-device measurements remain open.

## Correctness requirements exposed by the experiments

**A full check must let players change earlier choices.** In the regression case, a checker with the displayed early choices fixed reports zero exploitability. In the original game, each player can gain two points by changing their early choice. For a feasible pair $(x,y)$ in a two-player zero-sum game, the exact mean best-response gain is

$$
\tfrac12 \left[\max_{x'\in X_\ell}{x'}^\top A y - \min_{y'\in Y_\ell}x^\top A y'\right].
$$

The feasible sets enforce the declared strategy locks. The audit must consider branches reachable by any permitted deviation, including ones with zero displayed own reach. [Regression case and proof](https://github.com/yoniker/SolverPT/blob/23b55b4da60fd8a9f93f2fa55a5c3ae289488f5d/research/sequence-form-relay.md#game-and-regression-case)

**A cached strategy needs a certificate for the edited game.** A nearby change can preserve the active constraints or cross a boundary where a new deviation becomes profitable. The tested methods certify an interval for a single changed lock with the rest of the game fixed. At eight private types, 24 nearby edits to the second player's early lock fell from 406.81 ms to 46.90 ms. For one later lock at four types, 16 nearby edits rose from 115.54 ms to 192.90 ms, with 14 still requiring full solves. The speed benefit depends on the edit trace. [Early-lock data](relay-root-locks.csv) · [Later-lock data](relay-conditional-locks.csv) · [Archived proof](https://github.com/yoniker/SolverPT/blob/23b55b4da60fd8a9f93f2fa55a5c3ae289488f5d/research/sequence-form-relay.md#reuse-after-changing-an-early-lock)

**An explicit representation creates a size cost.** Writing $N$ strategy entries takes $\Omega(N)$ operations. In a black-box audit that probes individual terminal payoffs, an unseen payoff can hide a profitable deviation, so worst-case verification can require $\Omega(N)$ probes over $N$ such entries. Structured payoff access and compressed strategy output have different costs. [Archived bounds and literature survey](https://github.com/yoniker/SolverPT/blob/23b55b4da60fd8a9f93f2fa55a5c3ae289488f5d/research/stage0.md)

## Cold-solve scaling on the same game

Two fixed seeds per size, with locks. Each run builds a fresh LP, finds a candidate, reconstructs its exact certificate, and independently audits the resulting strategy. The solve column includes that check. The right column times another audit of the same displayed strategy. Data generation and Python imports are outside both timings. All eight cases certified zero exploitability. [measured@AMD EPYC 9V74, 1 vCPU] · [Raw scale results](relay-scale.csv)

| Private types per player | Stored payoff entries | Build and solve, ms | Standalone full audit, ms |
|---:|---:|---:|---:|
| 8 | 972–980 | 16–22 | 0.94–1.06 |
| 16 | 3,885–3,886 | 77–82 | 1.74–1.94 |
| 32 | 15,478–15,546 | 359–587 | 5.54–5.90 |
| 64 | 62,081–62,234 | 4,067–5,748 | 22.31–23.45 |

At the largest tested size the full-game audit took about 23 ms of a 4–6 second solve. The measured bottleneck is the combined optimization and exact certificate reconstruction. The benchmark measures one exact implementation and a fixed public decision structure. Performance of other algorithms or a specified approximate equilibrium remains open. Peak process RSS was 98,164 KiB. [measured@AMD EPYC 9V74, 1 vCPU]

## Reproduce the retained evidence

The source and detailed proof are recorded at `23b55b4da60fd8a9f93f2fa55a5c3ae289488f5d`. Run the following from a clone of this repository. The measured software was Python 3.12.14, NumPy 2.3.5, and SciPy 1.17.0. [Source revision](https://github.com/yoniker/SolverPT/tree/23b55b4da60fd8a9f93f2fa55a5c3ae289488f5d)

```sh
git worktree add --detach ../solverpt-repro 23b55b4da60fd8a9f93f2fa55a5c3ae289488f5d
cd ../solverpt-repro
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 taskset -c 1 python3 -B proto/signal_relay.py scale --sizes 8 16 32 64 --trials 2 --seed 701 --locked
```

The early-lock traces were measured at `577a7c2`. The later-lock and scale traces used the source revision above. [Benchmark commands](https://github.com/yoniker/SolverPT/blob/23b55b4da60fd8a9f93f2fa55a5c3ae289488f5d/research/sequence-form-relay.md)

## What remains unestablished

The exact implementation serves as a correctness reference. A full-size solver still needs a measured cold solve, an exact full-game check on the returned profile, and measurements after strategy locks on the same workload. The collected results give evidence about those components and leave full-size speed and accuracy open.
