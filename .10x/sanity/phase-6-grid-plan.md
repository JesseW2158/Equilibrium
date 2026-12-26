# Phase 6: the sensitivity grid (volatility by entry threshold)

**Status:** final, draft 2, 2026-12-24; advisor review applied. Written before any of these runs and before any selective learning output was opened.
**Spec:** section 7, Phase 6, "Sensitivity grid: volatility multiplier x informed activity". ADR-012 Decision 3. Descriptive, **out of regime**, no gate, no test seed.

## Question

How does the dealer that learned in the frequent market do, against the fixed-spread maker tuned there, when the market changes and nothing is refitted?

## Grid

- **Volatility multiplier:** 0.5, 1 and 2, on both `sigma_quiet` and `sigma_stressed`. The regime switching is unchanged.
- **Entry threshold:** 3, 6, 9 and 12 ticks for all three informed traders. A higher threshold means fewer trades. It is not "less costly informed trading" (ADR-012).
- **The two axes are not independent.** The multiplier also changes informed activity, because thresholds, noise offsets and the institutional limit stay in ticks. Each cell's informed shares are printed as a ratio to cell (1, 3) in the same arm.
- 12 cells. (1, 3) is the market both sides were fitted in. (1, 12) is the selective market with the frequent market's makers. It is not headline cell B: there the field is at 20 and both sides are refitted.

## Arms

Fixed field only: seats 5 to 7 are fixed-spread makers at 16. The grid says nothing about the learned field. Seat 4 is one of:
- **Adaptive:** 4c's FF learner as its most-played strategy, join, s = 1, f = 1 (99.8% of its average mix), with every dealer parameter as in `configs/phase4c/FF.json`. Run as a plain config, because the runner refuses a mix on a market it was not learned in. The report says that it is this strategy and not the full mix. In cell (1, 3) the config is that file unchanged (hash 7ca7438b112d60dd).
- **Fixed:** the fixed-spread maker at 14, the frequent market's tuned width.

Every other config differs from these only in the two sigmas, the three entry thresholds and seat 4.

## Runs

- Seeds 3,900-4,099, 200 per arm and cell, the same seeds in every cell, enforced by the tool. 24 arms, 4,800 runs of 10,000 steps. No seeds are added afterwards.
- `--log full`. The spread, the distance from V, the integrity items and divergence need the per-step files. Plain batch mode does not flag a diverged run, so the tool applies the core's rule itself: abs(reference - V) above 1,000 ticks from `market.csv`, or a builder violation or an inconsistent estimator from the seed's `run_meta.json`. Each cell is reduced to its per-seed statistics, and its raw files may then be deleted.
- Integrity items as in `phase6_light` (CONS, MK4, CAP, INF-PX, PAR), plus status Running and no rejected order. **A failure in any arm stops the grid and nothing is reported until it is explained.** A diverged run is not an integrity failure: it is kept, counted per arm, and the cell is also shown without that seed.

## Is the cell still a working market?

Per arm and cell: ANCHOR, CAPSHARE and ST3 with Phase 3's definitions and bounds, and mean abs(ref - V). A cell in which either arm fails ANCHOR or CAPSHARE is labelled **not anchored**, and one that fails ST3 **often one-sided**. A labelled cell is shown with its numbers, but is not used in any sentence about the grid as a whole.

## Statistics

- Per cell: the mean paired difference in **E**, adaptive minus fixed, with its 95% interval, and each arm's own mean E with its interval. `pnl_fund` is printed beside it. V has no drift, so both have the same expected value; 4b's intervals at 200 seeds were about +-4,200 in E and +-25,000 in `pnl_fund`. Wider ones are expected at multiplier 2.
- Also per cell: mean squared inventory of seat 4 in both arms, informed shares, and the spread: mean of best ask minus best bid at the end of the step, over two-sided steps, 1,001-10,000.
- E covers the whole run. The market statistics use steps 1,001-10,000.
- Percentile bootstrap over seeds, 10,000 resamples, seed 20261113. No multiplicity correction and no pass or fail. The cells share seeds, so their errors are correlated. With 12 uncorrected 95% intervals, about 0.6 would exclude 0 by chance if no cell had a difference.

## Wording

- Per cell "more", "less" or "no difference shown", from the 95% interval of the difference in E.
- **No claim about which maker is best in a cell.** Neither side nor the field at 16 is tuned there, so a cell shows how a fitted pair carries over.
- Neither side is refitted, but the two are not equally rigid. The dealer's skew uses a volatility all but fixed at its prior, so off multiplier 1 it is wrong by design. Its profit floor does adapt during the run, because the adverse-selection estimate is updated from its own market's trades. The fixed maker's width never changes. A difference off multiplier 1 may therefore reflect that adaptation, and the grid does not separate the two. Both are said beside the table.
- A trend across cells is described only as what the 12 intervals show. No test of a trend is planned.

## Order

Advisor review (done); tool and configs, tests first; predictions committed; **one run, only after the headline's test run has been read**; report. Cell (1, 3) repeats headline cell A on other seeds. It is the grid's reference point, not a second test of the headline.

## Predictions (2026-12-26, before the run)

Written after the headline was read. The rehearsal's per-cell values (seeds 1,900-1,905) are unread. Only cell (1, 3) has a measured premise: headline cell A gives +73,885 in E (adaptive 103,232, fixed 29,348). The selective market at a field of 20 gives +47,285 with both sides refitted, which is only a loose guide to (1, 12). The other rows are guesses, so their ranges are wide.

| Multiplier | Entry 3 | Entry 6 | Entry 9 | Entry 12 | Reading "more" in each |
|---|---|---|---|---|---|
| 0.5 | +45,000 (10,000 to 80,000) | +45,000 (10,000 to 80,000) | +40,000 (5,000 to 80,000) | +40,000 (0 to 80,000) | 85% |
| 1 | +74,000 (69,000 to 79,000) | +68,000 (50,000 to 85,000) | +58,000 (35,000 to 80,000) | +50,000 (25,000 to 75,000) | 97% |
| 2 | +200,000 (80,000 to 350,000) | +200,000 (80,000 to 350,000) | +190,000 (70,000 to 350,000) | +180,000 (60,000 to 350,000) | 93% |

- Ranges are 80%, for the mean paired difference in E, adaptive minus fixed.
- **Reason for the ordering:** the fixed width of 14 does not widen when volatility rises, so it loses more to informed traders. The dealer's floor adapts. At low volatility the fixed maker's loss to informed traders shrinks, so the gap shrinks.
- The fixed maker's own mean E is above its (1, 3) value at multiplier 0.5 (85%) and negative at multiplier 2 (85%).
- At least one cell at multiplier 2 is labelled not anchored or often one-sided (60%); no cell at multiplier 0.5 or 1 is (75%).
- No integrity failure (95%). At least one diverged run somewhere at multiplier 2 (25%).
