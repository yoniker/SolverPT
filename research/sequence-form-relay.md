# Signal Relay with early choices for both players

## Game and regression case

Signal Relay is an original game played for fictional points. Chance deals correlated private types. The first player chooses a public route. The second player sees it, then chooses a public response. Both players see the route and response before choosing final labels simultaneously. Each player remembers its own type and earlier action. A lock sets the probability of action 1 at any decision.

In a one-type example, the first player's scores for route and response pairs $(0,0),(0,1),(1,0),(1,1)$ are $0,-2,2,0$. Both final labels give the same payoff. The shown policy chooses route 0 and response 0. Fixing both early actions gives zero exploitability. With both early decisions available, the first player can choose route 1 for a two-point gain and the second player can choose response 1 for a two-point gain. This tests both players changing which continuation they reach. [estimate+math]

## Reference solver and independent check

Sequence form stores each action's realization mass. Decision masses sum to the player's own predecessor mass, or to one at a first decision. Different decisions after alternative opponent actions can each have the same predecessor. A lock makes action 1's mass equal to the locked probability times the predecessor mass. At zero own reach the equality holds and the lock stays defined.

Write the feasible sets as $Ex=e,\ x\ge0$ and $Fy=f,\ y\ge0$. The payoff is $x^\top A y$, with chance folded into the terminal score matrix $A$. The two endpoint chance distributions are integer tables of equal total mass. A prior tick out of 4,096 interpolates them. Solve $\min e^\top v$ subject to $Fy=f$, $y\ge0$, and $E^\top v\ge Ay$. The inequality multipliers give $x$. The opposite price vector $u$ obeys $F^\top u\le A^\top x$. [Koller, Megiddo, and von Stengel, 1996](https://ai.stanford.edu/~koller/Papers/Koller%2Bal%3AGEB96.pdf)

HiGHS proposes both flows and price vectors. Recover them with sparse integer elimination on their flow equations and active payoff equalities. Certify feasibility and equality of the two exact price objectives. Independently audit the displayed strategies by reading the original terminal score cells, weighting by chance and the opponent's full realization vector, and propagating exact best responses backward. At a free decision take the maximum or minimum as appropriate. At a locked decision take its prescribed mixture. Add all continuation values that share a predecessor. This includes deviations into branches with zero displayed own reach. Both gains must be exactly zero for the solver to accept a result. Failed reconstruction raises an error after one alternate optimizer attempt. [estimate+math]

## Run

The checked environment is Python 3.12.14, NumPy 2.3.5, and SciPy 1.17.0. The check verifies the two-point counterexample and agrees with exhaustive enumeration of pure continuation plans on six displayed profiles. It also verifies 144 equilibria with up to eight private types per player, endpoint priors, and early and late locks. [measured@AMD EPYC 9V74, 1 vCPU]

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 -B proto/signal_relay.py check
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 -B proto/signal_relay.py solve --types 4 --locked --lock a route.0 1/3 --lock b response.1.0 1/4 --lock a label.0.0.1 4/7
```

Decision names count from zero. `route.TYPE` is player A's early decision, `response.TYPE.ROUTE` is player B's early decision, and `label.TYPE.ROUTE.RESPONSE` is either player's final decision. The prior controls the chance table independently of those locks.

## Pick up here

Vary one lock at a decision with no earlier own action. The lock equation is $x_{I,1}=\lambda$, so only a right-hand side changes. Use the exact supported solution and price vectors to find an affine range of feasible strategies around the solved lock. Test both players and audit every reused profile across the whole game.
