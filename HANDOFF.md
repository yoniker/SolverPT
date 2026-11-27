# Handoff

- Stage 0, Step 1. Read `research/stage0.md` for the literature map, exactness proof, measurements, and reproduction commands. See `research/benchmark.csv` for raw run summaries.
- Prototype scope is an offline fictional-points game with public modes, a locked hidden root mixture, and optional locks at downstream decisions. The index repairs modes when their current strategy leaves its exact validity interval.
- Both methods pass exact integer best-response checks on all 10,752 edited and 48 cold profiles. On one EPYC 9V74 vCPU, indexed median updates sped up for small prior edits. Independent full checks took roughly 2 ms and removed the consistent gain. Peak RSS was 35,356 KiB. [measured@EPYC 9V74, 1 vCPU]
- The original handoff named a step brief. Used the supplied handoff and CFR papers as the starting material. The implementation compares the index with a direct exact solver in the same game.
- Assumptions. Evaluate deviations subject to declared locks. Priors and downstream locks use probability grids. Timings use compressed policies, with a separate full-tree payoff scan. Trials use a synthetic game and one cloud CPU, with no hardware conversion.
- Open questions. Indexed intervals have no established novelty claim. The measured tail calls for a comparison with lazy per-mode recomputation when a user opens only a few modes. A second hidden signal would test whether compact optimality regions survive beyond the one-dimensional example.
- The workspace has no configured Git remote.
