# A solver design for the four requirements

Use a **restricted-action solver with a full-tree best-response audit**. Train only the actions currently needed by each combo, then let the original game determine which omissions matter. Reuse exact payoff work across solves and lock edits. Retain a complete strategy for every decision so the audit covers later streets and decisions that a player can reach by deviating.

The tests support exact all-in payoff reuse and hard-lock pruning. An initial implementation that added actions to entire public nodes restored nearly all of the full training state on real flops. The design below uses combo-level support and prioritizes deviations by their contribution at the root. The 2-second and 5-second targets remain open for arbitrary spots.

## Full-tree accuracy

Let $G$ be the configured betting and chance tree with the current locks, $P_0$ the starting pot, and $\sigma$ the complete strategy profile. Let $B_i^G$ be the chip value of player $i$'s best admissible response against $\sigma_{-i}$, and let $V_i$ be that player's value when both play $\sigma$. Report

$$
E_G(\sigma)=100\frac{(B_0^G-V_0)+(B_1^G-V_1)}{2P_0}.
$$

At a locked combo, the best response must follow its specified mixture. In sequence form this is the linear constraint $x_{Ia}=p_{Ia}x_{\mathrm{parent}(I)}$ for each action $a$ at information set $I$. In a rake-free game, $V_0+V_1=0$, so two best responses suffice. For action-dependent rake, use both actual $V_i$. DCFR can propose candidates in that case. Its zero-sum convergence argument does not apply, and the sequence-form complementarity method is a reference for solving small raked subgames. [Behaviorally constrained games](https://proceedings.mlr.press/v70/farina17a.html) · [Two-player general-sum sequence form](https://research.ibm.com/publications/efficient-computation-of-equilibria-for-extensive-two-person-games)

Let $S$ be a working game with fewer allowed actions per combo. Extend its profile to all of $G$, using an admissible default continuation at decisions without training state. Each full-game best response uses that same opponent strategy. The training and omission errors then satisfy

$$
E_G(\sigma)=E_S(\sigma)+100\frac{(B_0^G-B_0^S)+(B_1^G-B_1^S)}{2P_0}.
$$

The extra term is nonnegative because every deviation legal in $S$ is also legal in $G$. A high $E_S$ calls for more training. A high extra term calls for adding omitted actions from a full best response. When $E_S$ meets the target and $E_G$ exceeds it, at least one full best response uses an omitted action. Adding such an action strictly increases support. This gives finite support expansion on a finite tree, assuming the working games can be solved to the necessary accuracy. Each expansion can still be expensive. [Extensive-Form Double Oracle](https://arxiv.org/abs/2103.06426) · [Adaptive regret-minimizing double oracle](https://jmlr.org/papers/v27/24-0652.html)

## Training and auditing

1. **Compile the game and share exact work.** Share public betting structure across physical boards where the legal actions match. Store separate strategy data where the observed board or history differs. Merge suit-equivalent work only when the permutation preserves both ranges, the applicable policies, and the locks in that part of the tree. Split those groups when a lock distinguishes cards or combos. At a called all-in, sum signed win counts over 990 unordered flop runouts or 44 turn runouts per compatible pair. Apply the resulting matrix to the opponent's reach vector and scale it by half the post-rake pot. Add chop EV on compatible reach for raked chip games. All other showdown values use the rank-ordered evaluator. [Payoff factorization](https://arxiv.org/abs/2112.03804) · [Suit isomorphism reference](https://github.com/b-inary/postflop-solver/blob/9d1509fe5077d019825f833eed04b16d342dfda1/src/card.rs#L247)
2. **Train on the actions needed by each combo.** Start with a policy derived from a smaller sizing pilot or a previously audited profile. Keep all nonzero locked actions. Allocate regret and averaging state when an unlocked combo needs another action. With the same physical game tree, compare DCFR and predictive updates by time to the same best-response threshold. Among actions outside support, prioritize the first omitted actions reached along a full best response. Weight their improvements by the compatible counterfactual reach and the responder's reach under that best response. This avoids expanding every action that helps a single combo deep in an unlikely branch. [Predictive CFR+](https://arxiv.org/abs/2007.14358) · [Regret-based pruning](https://www.cs.cmu.edu/~sandholm/www/regret-basedPruning.nips15.withAppendix.pdf)
3. **Audit the entire configured game.** Under a fixed opponent strategy, a subtree with zero opponent reach contributes zero. A hard lock that sets an action to zero for all combos forbids that branch. The audited player can still choose an unlocked action with zero probability in its displayed policy. An upper bound on one branch can prove it cannot exceed the best exact value already evaluated at a decision. Otherwise expand that branch during the audit. Cache exact continuation values only with the same opponent reach, opponent continuation policy, and responder constraints, or with a proved update for a changed input. The reference enumerator checks both best-response values. Near either threshold, use higher precision or an error bound so roundoff cannot create a pass. Treat sampled or learned values as candidate generators.
4. **Re-solve with edits in the same game.** Apply all proposed lock rows as one update and replace them in the previous strategy. Recheck that strategy at the root. Keep immutable card data and payoffs, and update everything whose reach or feasible choices change, including decisions before the edit. If the old profile misses the target, warm-start from its policy with counterfactual values recomputed in the edited game. The benefit of seeding after changes is empirical. The convergence result for policy warm-starts in a fixed game does not establish an improvement after changing the game. [Strategy warm starts](https://ojs.aaai.org/index.php/AAAI/article/view/10056)

Retain the audited continuation behind every current-street action. When the user asks for a later street, return the continuation from that version if it also passes the conditional threshold. A root accuracy bound can allow more conditional error on a rare line. When refining it, preserve the opponent's boundary counterfactual values through safe resolving, then recheck the root with the refined strategy. Include the conditional solve and verification in that request's time budget. [Safe and nested subgame solving](https://papers.nips.cc/paper_files/paper/2017/hash/7fe1f8abaad094e0b5cb1b01d712f708-Abstract.html)

For reuse during an audit, let $v_h(r)$ be the best-response value of a subtree for combo $h$ with incoming opponent reach $r$. Fix the opponent's policy inside the subtree and the responder's feasible actions. If $M$ bounds the absolute terminal utility, then

$$
|v_h(r')-v_h(r)|\le M\sum_{k\text{ compatible with }h}|r'(k)-r(k)|.
$$

For any fixed continuation, the value is linear in opponent reach and its per-opponent-combo coefficient has magnitude at most $M$. Taking a maximum over continuations preserves the bound. Compute the sum with the same card-removal pass as a fold payoff. A prior exact value plus this bound is an upper bound for the new value. Skip a branch only when that upper bound is at or below an already exact alternative for all eligible combos. If the policy or lock changes inside the subtree, invalidate the cached entry. This preserves an exact maximum and leaves the tightness and hit rate of the bound to be measured.

## Automatic sizing and resource limits

Generate a declared grid of legal sizes and reuse the same card and payoff data while testing menus. Against a fixed pilot opponent and its specified continuations, score a menu by summing each combo's best action EV over its compatible reach. Enumerate all one-size or two-size menus in that grid with all-in and passive actions retained, then solve the selected tree and audit it at the root. A wider grid audit can quantify the EV of deviations to excluded sizes with valid continuations. The pilot score optimizes an explicit fixed-opponent objective. Choosing the globally best menu after re-equilibrating each complete configuration is a different objective and has no demonstrated time bound here. Keep the selected tree for lock edits and preserve any sizes named by valid locks during a sizing run. Include grid evaluation in the cold solve time. [Automatic action abstraction](https://ijcai.org/proceedings/2015/75)

Use a compact public skeleton and bounded in-memory payoff caches. Measure peak process RAM and installed storage on the MacBookPro11,4 and Pixel 9a, including any model or precomputed data used by the candidate. The physical RAM size alone gives no process memory measurement. Avoid persisting a dense training state per spot.

## Evidence on actual Hold'em spots

These are two-worker release runs on an AMD EPYC 9V74 cloud host with a two-vCPU quota. Audit-only timings are the median of three checks of the same fixed uniform profile with locks applied. They exclude game and matrix construction. Best responses still account for the full legal tree. Raw results include construction, response values, and process peak RSS. [Raw timings](solver-design-results.csv)

| Spot | Public nodes | Explicit audit | Cached all-in audit | Matrix preparation | Matrix size |
| --- | ---: | ---: | ---: | ---: | ---: |
| One-size three-bet flop | 372,568 | 153 ms | 138 ms | 12 ms | 0.69 MB |
| One-size single-raised flop | 485,464 | 723 ms | 656 ms | 177 ms | 12.85 MB |
| Two-size single-raised flop | 2,033,484 | 3,096 ms | 2,789 ms | 168 ms | 12.85 MB |
| Three-bet flop with two asymmetric locks | 372,568 | 179 ms | 148 ms | 10 ms | 0.69 MB |

Across the seven paired audit inputs, including a raked game and combo-specific locks, the largest change in either best-response value was $3.82\times10^{-6}$ chips per hand. The matrix uses exact integer win/loss counts. The final arithmetic is floating point. With the matrix and full action support, the three-bet flop reached 0.1% in 66.03 s at a 16-sweep audit interval. JESolver previously reached the same target on the matched tree in 10.33 s with AVX-512 and 11.66–12.16 s with AVX2. The two-size flop audit still exceeds the entire 2-second budget on this host. [JESolver and SolverPT comparison](benchmarks.md)

The action-support prototype began with passive actions and all-in on the one-size flop, and with one ordinary size plus passive actions and all-in on the two-size flop. When an omitted action improved any combo, the prototype added it for the whole public node and restarted training on the expanded support. It measured the full original game after each stage.

| Three-bet flop | Elapsed | Regret and average state | Full-tree exploitability |
| --- | ---: | ---: | ---: |
| Restricted, 12 sweeps | 0.39 s | 8.63 MB | 78.72% pot |
| Restricted, two stages of 12 | 2.37 s | 72.85 MB | 62.26% pot |
| Restricted, three stages of 12 | 5.46 s | 140.65 MB | 24.68% pot |
| Full support, 24 sweeps | 6.24 s | 140.65 MB | 9.19% pot |

In a separate check with the matrix enabled, the first 12 sweeps left 9.95% pot exploitability in the working game and 78.75% in the full game. Omitted actions accounted for 68.80 percentage points of the gap. The two-size single-raised flop reached 3.54 GB of training arrays after three eight-sweep stages and still had 96.89% pot exploitability. The experiment rejects eager public-node expansion as the default. It leaves open how much combo-level support, targeted continuation updates, and policy warm starts can save.

When an existing lock forces the root to shove, pruning impossible branches reduced solution time from 4.75 s to 0.12 s. Both runs took 16 sweeps and ended at 0.03244% pot. This covers a special case of R2. In the normal session path, replacing that lock with a mixed root lock and a turn lock for specific club and heart combos on `check,check,9c` ended after 5.16 s at 13.48% pot. The edit reused the compiled tree and required more training. It missed both gates. [Lock fixtures](fixtures) · [Raw timings](solver-design-results.csv)

The current automatic-sizing path rejected a three-candidate single-raised flop before the pilot trained. Its dense allocation estimate was 10,148 MiB against a 2,048 MiB configured budget. The estimate covered 1,243,760,672 action-by-combo entries in the pilot. This supports generating and testing candidate sizing branches in a shared skeleton as needed. [Automatic-sizing fixture](fixtures/srp-flop-auto.toml)

## Explainability and teachability

Run explanation queries on the audited snapshot after returning the solve. Show the EV of selecting each action with the current opponent and continuation policies, the EV change from replacing the combo's mix, and the change in whole-tree exploitability when requested. Normalize combo EV by compatible opponent reach. To explain a range frequency, weight each combo's action probability by its own reach times its compatible opponent reach, then show the largest group contributions. A zero-compatible-reach combo has no conditional EV at that decision.

For a rake-free spot, changing an unlocked combo's policy alters only the *other* player's best-response value, so one new best response suffices to measure the exploitability change when the original audit is cached. With action-dependent rake, also update the expected profile payoffs. This distinguishes the immediate EV cost of a choice against a fixed opponent from how much a best-responding opponent can gain. Report explanations as numeric evidence that a later question-answering interface can cite.

For teaching, group audited combos by hand class, draw, or blocker and show the strategy differences within each group. Compare the exact profile with a simplified candidate, including affected range mass, EV change, and the full root audit. Keep the exact strategy as the solution. A human-learning claim would require measuring how accurately players use the summaries. [Decision trees for summarizing game strategies](https://www.mdpi.com/2073-4336/8/4/49)

On the three-bet turn fixture, the audited profile reached 0.09867% pot and bet 1.6824% of its range, including all-ins. Both combos below are ace-king suited. The heart combo has a flush draw on this board.

| Combo | Bet 11.88 chips | Bet EV minus check EV | Exploitability if forced to check |
| --- | ---: | ---: | ---: |
| AhKh | 6.2543% | −0.01446 chips | 0.12351% pot |
| AcKc | 0.0601% | −0.24923 chips | 0.09854% pot |

Forcing AhKh to check increases its conditional EV by 0.00092 chips against the incumbent opponent. It also removes enough of a mix to raise the best-response gap above 0.1%. The same simplification for AcKc preserves the target in this comparison. This is a measured example of a strategy summary and a cost of simplification.

## Reproduce the experiments

```sh
cargo build --release --locked --examples --bin solverpt
export RAYON_NUM_THREADS=2
target/release/examples/bench_audit research/fixtures/srp-flop-2.toml 0
target/release/examples/bench_audit research/fixtures/srp-flop-2.toml 32
target/release/examples/bench_support examples/flop.toml 12 4 jam
target/release/examples/bench_support examples/flop.toml 12 4 full
target/release/examples/bench_support examples/flop.toml 12 2 jam 32 gap
target/release/examples/bench_support examples/flop.toml 16 32 full 32
target/release/examples/bench_support research/fixtures/srp-flop-2.toml 8 3 one
target/release/solverpt solve research/fixtures/flop-pure-lock.toml
target/release/solverpt solve research/fixtures/srp-flop-auto.toml
target/release/examples/bench_explanation research/fixtures/3bet-turn-1.toml AhKh check
target/release/examples/bench_explanation research/fixtures/3bet-turn-1.toml AcKc check
```

For the timed asymmetric edit, copy the pure-lock fixture, set its time limit to 5000 ms, and pipe the commands into the session. The cold pure-lock comparison uses the unmodified fixture on the previous reference commit and this version. The support benchmark uses fixed sweep counts and may exceed the interactive memory and time settings on wide trees. [Edit commands](fixtures/lock-edit.jsonl) · [Reference commit](https://github.com/yoniker/SolverPT/commit/1e1639cd9d75d9a7f37d284135e99e4b74083fbd)

## Acceptance status

The full-tree stopping criterion and hard-lock semantics enforce the strategy accuracy and lock rules. The timing and memory requirements remain open. The main bottlenecks are extracting a good candidate without growing to dense state and auditing wide flops fast enough to leave time for sizing and training. The decisive measurements are a cold two-size flop with automatic sizing and a warm combo-specific lock edit, followed by the same checks on both target devices. R3 and R4 use the certified profile and can run independently of the timed solver path.
