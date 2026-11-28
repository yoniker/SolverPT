# Handoff

Start with [the design assessment](research/design-assessment.md). It collects the research that bears on a larger solver.

- **Whole-game verification.** Freezing earlier choices hid profitable deviations. The exact check has to consider all permitted changes under the declared locks.
- **Cold scaling.** At about 62,000 payoff entries, build and solve took 4.07–5.75 seconds. The full-game audit took 22–23 ms by itself. The raw results establish the bottleneck of the measured implementation. [measured@AMD EPYC 9V74, 1 vCPU] · [Scale results](research/relay-scale.csv)
- **Lock edits.** All 864 early-lock and 384 later-lock benchmark queries matched the direct value and had zero exact exploitability. Speed depended on how often the edited lock left the certified interval. [Early-lock results](research/relay-root-locks.csv) · [Later-lock results](research/relay-conditional-locks.csv)

The current tree holds the assessment and its raw evidence. The source that produced those results is at `23b55b4da60fd8a9f93f2fa55a5c3ae289488f5d`, with reproduction commands in the assessment. [Source revision](https://github.com/yoniker/SolverPT/tree/23b55b4da60fd8a9f93f2fa55a5c3ae289488f5d)

The requested next milestone is an end-to-end solver. On full-size workloads, check exact full-game exploitability and measure cold-solve time, memory use, and re-solve time after nodelocks. The reference devices are the MacBookPro11,4 and Pixel 9a. These measurements and the implementation are still open.
