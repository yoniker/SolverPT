# Postflop engine source

The engine is derived from Wes Sander’s MIT-licensed `ucsandman/postflop` at revision `5fc7ee3d92b823b6c58e4f58cbee7d50d5e9e6de`. The copyright and license for that source are in `LICENSE`.

SolverPT uses the engine’s Hold’em range parsing, hand evaluation, vector-form Discounted CFR, and full-tree best-response traversal. Changes in this copy include configurable chip granularity and minimum bets, public action selection, lock edits on the same tree, payout-aware exploitability, and discounting in the regret update.

[Upstream revision](https://github.com/ucsandman/postflop/tree/5fc7ee3d92b823b6c58e4f58cbee7d50d5e9e6de)
