# Handoff

- Current step is to test compiled schedules with private information on both sides. The exact reference solver is in `proto/signal_switch_two_signals.hpp` and its CLI is in `proto/signal_switch_two_signals.cpp`. [Proof and reproduction](research/two-private-signals.md)
- The reference enumerates arrangement vertices, reconstructs both players' policies, and checks exact gains with locks. It passed 577 equilibrium cases and two hand-computed nonzero cases. Next compare a line sweep and a compiled prior schedule against this reference. [measured@AMD EPYC 9V74]

- The previous milestone was a compiled exact solver and exploitability check for the one-probability version of Signal Switch. See `research/policy-schedules.md` for the proof and measured trade-offs. The original literature map and repair index remain in `research/stage0.md`.
- Each public mode compiles a schedule of optimal strategies across all root probability ticks. A local first-player lock rebuilds its mode. The second player can be locked directly.
- The exact exploitability check uses cumulative payoff sums and returns both players' gains as fractions. A terminal scan found zero gains for all 16,896 edited profiles across both solvers and agreed exactly with the fast check for the 8,448 scheduled profiles. Known nonzero cases and 1,200 randomized candidate strategies also matched.
- Across four edit workloads and 4,096 modes, the summary check took 0.124–0.156 ms at p50. A terminal scan took 1.947–1.998 ms. Scheduled edit, policy reads, and check took 0.242–0.303 ms. Median setup was 41.2 ms. Peak process RSS was 42,840 KiB. [measured@AMD EPYC 9V74, 1 vCPU]
- Assumptions. This fictional-points game uses a fixed hidden root mixture and optional downstream locks. Deviations honor those locks. The fast check accepts cutoff-and-tie policies and considers all feasible best responses. The output is a compact policy per mode. Target-device timings remain open.
- The publish target is `main` in `yoniker/SolverPT`.
