# Phase 5: stylized facts, definitions (fixed before any data is read)

**Status:** final, 2026-12-23; advisor reviews 1 and 2 applied. Written before any of these statistics was computed on simulator output. This file is committed before any of 4c's evaluate output is opened.
**Spec:** section 7, Phase 5: excess kurtosis, autocorrelation of squared returns, lag-1 autocorrelation of trade-price returns, "reported as found". There is no gate and no threshold.

## The question behind it

The fundamental V already has a two-state volatility (ADR-002). A price that only follows V shows fat tails, volatility clustering, and tails that thin out at longer scales. These three facts are therefore called **inherited from V** unless the numbers say otherwise.

What V gives in closed form (sigma ratio 5, stressed share 1/11, regime autocorrelation 0.989 per step):

| | h or L | value |
|---|---|---|
| Excess kurtosis of V | h = 1, 10, 100 | 14.1, 13.6, 10.1 |
| Autocorrelation of V's squared returns | L = 1, 10, 50, 100 | 0.289, 0.261, 0.168, 0.097 |
| Either, within one regime | any | 0 |

So every price statistic stands beside the same statistic of V on the same seeds. **A difference says that the price has more or less of the property than V. It does not identify a cause:** lag behind V, the half-tick grid, noise in the mid and steps with an empty side all enter it. The cleanest comparison is within a regime, where V gives 0.

## Data

- The four evaluate populations of 4c's attempt, 200 seeds each, `market.csv` and `trades.csv`. **N4 is the headline;** FF, N2 and N1 go in an appendix table. No new simulation.
- These seeds (51,200-51,399) were used by 4c. This is a re-read, not fresh evidence; it feeds no gate and no parameter.
- Phase 5 opens the files only after 4c's verdict is final, because 4c's crash rule counts opening one as "read". If the attempt is void, its rerun is used. If that is void too, Phase 5 waits for the user.
- A population that fails ANCHOR in 4c is labelled "not anchored" here.
- Development and tests use synthetic series only.

## Series

- Base price: the end of step 1,000. Returns cover steps 1,001 to 10,000: 9,000, 900 and 90 returns at h = 1, 10 and 100, over non-overlapping blocks, r = ln(p at the block's end / p at its start).
- **Price:** `reference_price`. **Control:** `fundamental`. **Grid control:** `fundamental` rounded to the nearest half tick, for K-1 and ZERO only.
- **Trade price, per fill (TR-FILL):** ln of consecutive fill prices in file order. **Per step (TR-STEP):** the last fill price of each step with a fill. Fills of steps 1,001 to 10,000 only, so no return crosses the start of the window. One order that walks several levels gives several fills, and fills at one price give zero returns; both affect TR-FILL. These rows have no V control.
- **Within a regime:** step t qualifies if the regimes of steps t-20 to t are all equal, so every informed signal (longest lag 20) comes from the current regime. The price may still be catching up after a switch, so a sensitivity row uses 100 steps instead of 20, for the quiet regime. Pairs for an autocorrelation lie inside one spell.

## Estimators

Per-seed ratios are biased, by different amounts at 9,000 and 90 returns, and a seed has only about 8 stressed spells. So moments are pooled first and the ratio is taken last:

- **K** = (sum of r^4 over all seeds / N) / (sum of r^2 over all seeds / N)^2 - 3, with N the total number of returns used; moments are about zero. A seed with no qualifying step contributes nothing but stays in the bootstrap draw.
- **Own-seed rows** (within a regime only). K, own variance: each seed's returns are first scaled so that their mean square in the regime is 1. VC, own mean: each seed's own regime mean of r^2 is subtracted instead of the pooled one. Both are biased slightly below 0, by the order of 1/n with n the seed's qualifying steps; V's own-seed row carries a bias of the same order.
- **VC-L, AC-1, TR** = sum over seeds of the lag-L products / sum over seeds of the squares, each divided by its count, after subtracting one mean pooled over all seeds (per regime for the within-regime rows). Lag products are formed within a seed only, never across two seeds.
- **Intervals:** 95% percentile bootstrap over seeds (`bootstrap_ci`, 10,000 resamples, seed 20261113), with the whole statistic recomputed in each resample. Price and V use the same resampled seeds, so their difference is paired.

## Statistics

| Id | Statistic | For |
|---|---|---|
| K-1, K-10, K-100 | Excess kurtosis by scale | price, V |
| K-1 minus K-10, K-10 minus K-100 | Thinning of the tails with scale | price, V |
| VC-1, VC-10, VC-50, VC-100 | Autocorrelation of squared 1-step returns | price, V |
| **W-K-1, W-VC-1, W-VC-10** | The same within the quiet and within the stressed regime. **Main evidence** | price, V (expected 0) |
| W-K-1 and W-VC-1 at 100 steps | Sensitivity: quiet steps whose regime has been unchanged for 100 steps | price, V |
| W-K-1, own variance; W-VC-1 and W-VC-10, own mean | Check: each seed's own regime variance or mean instead of the pooled one | price, V |
| AC-1 | Lag-1 autocorrelation of 1-step returns | price, V |
| TR-FILL, TR-STEP | Lag-1 autocorrelation of trade-price returns | trades |
| ZERO | Share of 1-step returns equal to 0; mostly steps in which the quotes did not move | price, V rounded |
| ONE-SIDED | Share of steps with an empty side. The reference price then switches from the mid to the last trade, which makes jumps | book |
| K-1 two-sided | K-1 without returns that start or end on a one-sided step | price |
| Seed checks | Median per-seed K-1; the largest seed's share of the summed fourth moment | price, V |

A quantity whose pooled denominator is 0 or has no terms is "not reported". The number of seeds that contribute to each row is printed.

## Wording, fixed now

- **A confound in the rows that pool seeds.** Each seed draws its own strategy profile, so the price's variance can differ between seeds. Pooling alone then puts K and VC above 0, at every lag, with nothing inside any run. The own-mean and own-variance rows remove this. A within-regime row is called clustering, or fat tails, inside a run only if its own-seed version is also above 0 and larger than V's. The unconditional K and VC rows have no such check, so there the price can exceed V for this reason alone.
- **Lag.** A price that adjusts to V over several steps gives W-VC above 0; a pure delay gives about 0. So a W-VC near 0 does not show that the price follows V without lag.
- Sign: "above 0", "below 0" or "not distinguished from 0", by the 95% interval.
- Against V: "larger than V's", "smaller than V's" or "not distinguished from V's", by the interval of the paired difference.
- With 200 seeds a tiny effect can be distinguished from 0, so the size is always given beside the word.
- Expected, stated now: TR-STEP below 0 (bid-ask bounce).
- The rows are descriptive and carry no multiplicity correction. No simulator parameter is changed because of them.

## Not done

- **SPY comparison** (optional in the spec): it needs downloaded vendor data, so it waits for the user's decision.
- Long memory of order-flow signs: not in the spec, and the institutional trader's sliced orders would produce it by construction.
