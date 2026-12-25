# Phase 5 walkthrough: stylized facts

Run once on 2026-12-24, after 4c's verdict was final, on 4c's four evaluate populations (seeds 51,200-51,399, 200 each; no new simulation). Definitions: `.10x/sanity/phase-5-definitions.md`, committed before any of this output was opened. Full tables: `.10x/sanity/phase-5-facts-report.md`. Descriptive only: no gate, no multiplicity correction, and nothing was changed because of it.

## The control works

V's own values match the closed forms written down in advance: kurtosis 14.1, 13.6 and 9.7 at 1, 10 and 100 steps (theory 14.1, 13.6, 10.1), autocorrelation of squared returns 0.288, 0.263, 0.172 and 0.101 at lags 1, 10, 50 and 100 (theory 0.289, 0.261, 0.168, 0.097), and nothing distinguishable from 0 within a regime.

## Four learning dealers (N = 4, the headline)

| Fact | Price | V | Reading |
|---|---|---|---|
| Fat tails, 1 step, inside a quiet regime, own variance | 12.9 [8.6, 18.5] | 0.0 | larger than V's |
| The same, stressed regime | 6.8 [4.8, 9.6] | 0.0 | larger than V's |
| Volatility clustering, lag 1, quiet, own mean | 0.180 [0.153, 0.214] | 0.0 | larger than V's |
| The same, stressed | 0.114 [0.056, 0.259] | 0.0 | larger than V's |
| Kurtosis over 100 steps, regimes pooled | 9.98 [9.19, 10.8] | 9.73 | not distinguished from V's |
| Clustering at lag 100, regimes pooled | 0.017 [0.010, 0.031] | 0.101 | smaller than V's |
| Lag-1 autocorrelation of price returns | 0.480 [0.473, 0.487] | 0.003 | larger than V's |
| Lag-1 autocorrelation of trade-price returns, per step | -0.289 [-0.293, -0.286] | - | below 0, as expected |

- **Within one volatility regime, inside a run, the price has fat tails and volatility clustering; V has neither there.** The own-seed rows are above 0 and larger than V's in both regimes, at lag 1 and at lag 10 (0.074 quiet, 0.038 stressed), so this is not an effect of pooling runs that differ. It does not identify the cause: lag behind V, the half-tick grid, noise in the mid and empty book sides all enter it.
- **At the 100-step scale the excess kurtosis is not distinguished from V's** (difference 0.25 [-0.34, 0.81]), so by the definitions it is called inherited from V. This does not show that trading contributes nothing.
- **With regimes pooled, the price has less volatility clustering than V at lags 10, 50 and 100** (0.076, 0.029 and 0.017 against 0.263, 0.172 and 0.101). At lag 1 it is not distinguished from V's (0.161 against 0.288; difference -0.127 [-0.198, 0.002]). Phase 5 does not identify the cause.
- **The trade price bounces,** as stated in advance.
- **Sensitivity.** Using only quiet steps whose regime has been unchanged for 100 steps instead of 20, the quiet kurtosis is 8.1 [6.2, 10.9] instead of 18.7 [9.9, 30.1], and lag-1 clustering is 0.215 instead of 0.180. Both stay above 0 and larger than V's. So part of the quiet-regime tail may come from steps soon after a switch. The difference was not tested, and this row has no own-seed version.
- **The strategy-profile confound is nearly absent here,** because every N = 4 seat puts at least 99.9% on one strategy. The gap between pooled and own-variance kurtosis (18.7 against 12.9 quiet, 16.8 against 6.8 stressed) is more likely due to a few runs with extreme moves.
- **The price does not move on 21.6% of steps,** against 9.2% for V rounded to the half tick.

## Two readings that need care

- **One-step returns of the reference price are strongly autocorrelated** at N = 4: 0.48, against 0.18 in the fixed field, 0.17 at N = 2 and -0.03 at N = 1. Two mechanisms in the model could produce it: the price takes several steps to follow V, and the dealers quote relative to each other's quotes with shifts that last several steps (each centres on the best rival quotes and adds an order-flow shift over the last 10 steps, which is nearly the same for all four). Phase 5 tests neither; the second comes from reading the code. The populations differ in the strategies learned as well as in the number of dealers, so this is not an effect of N alone.
- **The unconditional one-step kurtosis (48.8 at N = 4) should not be quoted alone.** One seed of 200 (51,244) supplies 35% of the fourth moment. Its largest move is a one-step jump of 154 basis points: all four dealers' asks were filled in one step and buying reached an old noise order far above, while V hardly moved. The book was not empty at the end of that step, so the row without one-sided steps does not remove it (48.6). The median run is at 14.5, not distinguished from V's 13.6. In the fixed field one seed (51,340) supplies 37%, through two successive jumps while a side was empty; without one-sided steps the kurtosis there falls from 16.8 to 8.8. These two seeds were opened after the tables were read.

## The other populations

- With one or two dealers the one-step tails are much heavier than at N = 4 (own variance, quiet: 50.3 at N = 1, 33.4 at N = 2, 12.9 at N = 4, 6.6 in the fixed field). In the stressed regime the order differs: 14.5, 16.6, 6.8 and 3.9. No test of either ordering was planned.
- In the fixed field the median run has thinner one-step tails than V (6.1 against 13.6), and the 10-step kurtosis is also below V's (8.2 against 13.6). There the tails do not thin from 10 to 100 steps (difference -1.23 [-2.20, -0.28]).
- Clustering inside a regime is above V's at lag 1 in all four. At lag 10 in the stressed regime of the fixed field the own-mean row is not distinguished from 0, so clustering is not claimed there.
- An empty side occurs on 1.9% of steps at N = 1, 0.45% at N = 2, and 0.06% or less in the others.

## Limits

- The seeds were already used by 4c, and the strategies come from one learning run per population.
- The SPY comparison, optional in the spec, was not done: it needs downloaded vendor data and the user's decision.
