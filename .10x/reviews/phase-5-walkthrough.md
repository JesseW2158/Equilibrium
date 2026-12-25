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

- **Inside a run the price has fat tails and volatility clustering that V does not have.** Both own-seed checks hold in both regimes, so this is not an effect of pooling runs that differ. It does not identify the cause: lag behind V, the half-tick grid, noise in the mid and empty book sides all enter it.
- **At the 100-step scale the tails are what V gives.** They are inherited from the two-state volatility put into V, not produced by trading.
- **Long-lag clustering is weaker than V's,** not stronger: one-step price returns carry noise that V's do not.
- **The trade price bounces,** as stated in advance.

## Where it does not look like a real market

- **One-step returns are strongly predictable** at N = 4: autocorrelation 0.48, and 0.18 and 0.17 in the fixed field and at N = 2 (-0.03 at N = 1). Liquid markets show values near 0. A price that takes several steps to reach V would do this. Phase 5 does not test that explanation.
- **The unconditional one-step kurtosis (48.8 at N = 4) should not be quoted alone.** One seed of 200 (51,244) supplies 35% of the fourth moment, through a one-step jump of 154 basis points when the ask side was swept. The typical run is at 14.5, not distinguished from V's 13.6. The fixed field has the same feature (seed 51,340, 37%). Looking at these two seeds was done after the tables, and is labelled so.

## The other populations

- With one or two dealers the one-step tails are much heavier than at N = 4 (own variance, quiet: 50.3 at N = 1, 33.4 at N = 2, 12.9 at N = 4, 6.6 in the fixed field). No test of this ordering was planned.
- Clustering inside a regime is above V's at lag 1 in all four. At lag 10 in the stressed regime of the fixed field the own-mean row is not distinguished from 0, so clustering is not claimed there.
- An empty side occurs on 1.9% of steps at N = 1, 0.45% at N = 2, and 0.06% or less in the others.

## Limits

- The seeds were already used by 4c, and the strategies come from one learning run per population.
- The SPY comparison, optional in the spec, was not done: it needs downloaded vendor data and the user's decision.
