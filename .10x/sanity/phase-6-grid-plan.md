# Phase 6: the sensitivity grid (volatility by informed activity)

**Status:** draft 1, 2026-12-24, not yet reviewed. Written before any of these runs and before any selective learning output was opened.
**Spec:** section 7, Phase 6, "Sensitivity grid: volatility multiplier x informed activity". ADR-012 Decision 3. Descriptive, **out of regime**, no gate, no test seed.

## Question

How does the dealer that learned in the frequent market do, against the fixed-spread maker tuned there, when the market changes and neither is refitted?

## Grid

- **Volatility multiplier:** 0.5, 1 and 2, on both `sigma_quiet` and `sigma_stressed`. The regime switching is unchanged.
- **Informed activity:** entry threshold 3, 6, 9 and 12 ticks for all three informed traders. A higher threshold means fewer trades. It is not "less costly informed trading" (ADR-012).
- 12 cells. (1, 3) is the market both sides were fitted in. (1, 12) is the selective market with the frequent market's makers.

## Arms

Fixed field only: seats 5 to 7 are fixed-spread makers at 16. Seat 4 is one of:
- **Adaptive:** 4c's FF learner as its most-played strategy, join, s = 1, f = 1 (99.8% of its average mix), with every dealer parameter as in `configs/phase4c/FF.json`. Run as a plain config, because the runner refuses a mix on a market it was not learned in. The report says that it is this strategy and not the full mix.
- **Fixed:** the fixed-spread maker at 14, the frequent market's tuned width.

## Runs

- Seeds 3,900-4,099, 200 per arm and cell, the same seeds in every cell. 24 arms, 4,800 runs of 10,000 steps, `--log summary`.
- Integrity as in `phase6_light`. A cell with a failed item is not reported and is named.
- A diverged run is kept, counted and shown, as in the headline plan.

## Statistics

- Per cell: the mean paired difference in **E**, adaptive minus fixed, with its 95% interval, and each arm's own mean E with its interval. E and not `pnl_fund`: 4b's paired intervals at 200 seeds were about 4,200 wide each way in E and 25,000 in `pnl_fund`. `pnl_fund` is printed beside it.
- Also per cell: mean squared inventory of seat 4 in both arms, informed volume, the mean quoted spread.
- Percentile bootstrap over seeds, 10,000 resamples, seed 20261113. No multiplicity correction and no pass or fail.

## Wording

- Per cell "more", "less" or "no difference shown", from the 95% interval of the difference in E.
- **No claim about which maker is best in a cell.** Neither is tuned there, so a cell shows how a fitted pair carries over.
- The dealer's volatility estimate is all but fixed at its prior (half-life 1,000,000 steps), so off the multiplier 1 it is wrong by design. The fixed maker's width is equally unadjusted. Both are said beside the table.
- A trend across cells is described only as what the 12 intervals show. No test of a trend is planned.

## Order

Advisor review; tool and configs, tests first; predictions; one run; report.
