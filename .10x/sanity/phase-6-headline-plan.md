# Phase 6 headline test: plan

**Status:** final, 2026-12-25 (n, interval and predictions below; the advisor's pre-run review applied; waiting for the user's go-ahead for the run). First committed 2026-12-24 while 4c's last learning run was going, before any 4c payoff, mix or regret was read. The advisor's review 1 is applied. **User decision, 2026-12-24, still before any 4c result was read:** the 24-width grid, the target of 2,000 with a cap of 50,000, and the divergence rule are approved.

ADR-006 fixes the protocol. This file fills in what it leaves open. Later edits only fill in baseline widths, sds, n and hashes; any other edit is listed at the end with its reason.

## Cells

| Cell | Field (three seats) | Adaptive agent in seat 4 | Fixed-spread rival in seat 4 |
|---|---|---|---|
| A. fixed, frequent | makers at 16 | the FF mix | 14 |
| B. fixed, selective | makers at 20 | the selective FF mix | 19 |
| C. learned, frequent | seats 5-7 of N4, frozen | seat 4's own N4 mix | 64 (step 7; close to not quoting) |
| D. learned, selective | seats 5-7 of selective N4, frozen | seat 4's own mix | 64 (step 7; close to not quoting) |

- Every arm is `--mode evaluate`; the rival is `--swap 4:<width>`. The other dealers' drawn strategies are the same in both arms of a seed.
- **Descriptive arms, outside the four-cell family:** the rival at 16 in cell B; and the rival at 10 in cell A, as a link to 4b (the baseline there moved from 10 to 14).

## The baseline grid

- **The gap.** In the frequent field (three at 16), widths 10 and 12 earn 26,520 and 26,280, and 16 earns -1,398. Widths 13, 14 and 15 were never run. In the selective field the same kind of gap hid the best width: 19, at 5,291, against 2,195 for the best on the coarse grid.
- **Rule.** Every cell's rival is the best of 24 widths: 1 to 20, 24, 32, 48 and 64. The missing widths are run once, on the seeds of the widths already run (701-900 frequent, 2,200-2,399 selective). Largest mean E, ties to the smaller. An edge winner is accepted and described as in ADR-012. No further extension. On these seeds this can only make the rival stronger.
- This lifts ADR-012's "no further extension" for step 1c and widens step 7's 18 widths, before any run on the added widths.
- **The field stays at 16 and 20.** g(16), and possibly w*, would change on the finer grid. 4b's B10 was the best width on the grid, not the best width; its D minus B10 is not recomputed. The frequent dealer's parameters were measured with the focal maker at 10, and stay.

## Number of seeds

- **Target:** a 95% half-width of at most 2,000 tick-shares in `pnl_fund` in every cell. Forecast from 4b (D minus B10, sd about 182,500, a different dealer): about 35,200 seeds.
- The sd of the paired difference is measured on 3,300-3,499 in every cell, by a tool that prints the sd and nothing else. n_power = (1.96 sd / 2,000)^2 x 1.1.
- **n = max(200, the largest n_power of the four cells)**, rounded up to a multiple of 100, capped at 50,000. One n for all cells. The cap amends ADR-006. The target may be missed slightly, since the sd is estimated from 200 seeds; n is not extended if it is.
- The fixed-spread rival has no inventory control, so its `pnl_fund` is very noisy. The difference in E has the same expected value and is far more precise (4b: +-4,200 at n = 200). **The headline stays `pnl_fund`.**
- Test seeds 1,000,000 to 1,000,000 + n - 1, the same in every cell. One attempt. The sd, target and n go into decisions.md before the first test run.

## Order

1. This plan is committed, before any 4c result is read.
2. 4c's verdict; selective learning; step 8.
3. The missing widths (prediction first), then step 7.
4. The headline tool is written, rehearsed on plumbing seeds and reviewed by the advisor.
5. Power run; sd and n recorded.
6. Committed: all configs, the four `final.json` files, and a table of config, learn and mixes hashes for each arm.
7. REPRO of the runner build against 4c's learning build on the earlier configs.
8. Predictions for every cell, with premises.
9. The final plan and the test-seed interval are committed. A tested change lets `evaluate`, and no other mode, use the one test interval listed in `configs/seeds.json`. The void block is not listed until a void is declared.
10. The run. The headline tool refuses to run unless this plan is committed, and records its SHA-256. One clean commit builds the runner for every arm. Every arm is recorded in decisions.md with its config hash.

## Too-good triggers

Computed first. The tool prints only whether each fired. If any fires, nothing else is read until the advisor has decided.

- (a) In any of the 8 headline arms, the interval of the focal seat's mean `inventory_fund` excludes 0 (two-sided, level 1 - 0.05/8 over the 8 headline arms). Its expectation is exactly 0 unless something sees future V.
- (b) In any cell, the mean difference in E, adaptive minus fixed, is above 75,549, the upper end of the largest difference examined so far (4b, D minus B10). This is a prompt to look, not a bound.
- (c) In any cell, the adaptive agent's pooled V-based adverse part per share, s(V_t - c_t), is at or above 0.
- **LOOK** (4c's statistic, horizon 10): on the first 200 test seeds, the per-seed total of s q (V_t+10 - V_t) over all fills of the dealer seats of each cell's adaptive arm (seat 4 in A and B, seats 4 to 7 in C and D). Four statistics, two-sided at level 1 - 0.05/4. An interval that excludes 0 is handled like a fired trigger. If a test then shows a defect the attempt is void; otherwise the reading is labelled "LOOK flagged, no defect found".
- For (c), LOOK and the full-log integrity items, the first 200 test seeds of every arm are also run with `--log full` in the same attempt. Their `summary.csv` rows must equal the summary-only run's byte for byte.

### Release of trigger (b)

Fixed 2026-12-25, before any test seed. The limit of 75,549 stays, although cell A is predicted at about 75,000 in E: changing a trigger after payoffs have been seen is worse than an avoidable hold.

- **If (b) fires in cell A only,** the reading is released when all three hold: every integrity item passes (ACCT recomputes E from the trades); no (a), (c), LOOK or builder hold fired in cell A; and the mean E is in [100,000, 106,500] for the adaptive arm and in [24,000, 34,000] for the rival. The tool prints pass or fail for each band and no number.
- The bands come from what was known before the run: 103,273 in training for the adaptive maker, and 28,980 [25,434, 32,364] on tuning seeds for width 14.
- **If a band fails,** the cause is investigated. If no defect is found, the reading is released with the label "trigger (b) fired, no defect found". A result is not withheld for its size.
- A firing in B, C or D is not expected and needs a full advisor review.
- `pnl_fund` is never used to decide a release.
- Nothing under `python/` is committed between the run and the reading, because a release needs the same analysis code as the held run.

## Void

- **Void:** a failed integrity item (4c's list), a halted run, a missing or unreadable seed from a job that reported success, or a simulation defect found later. Both runs are kept and the reason is recorded.
- The void block, 1,100,000 to 1,100,000 + n - 1, is used once, only after a defect is fixed with a test that failed first. A second void stops Phase 6 and goes to the user.
- **Diverged run with no defect behind it:** no rerun and no seed dropped, because either would select on the outcome. The headline keeps every seed, is labelled with the number of diverged runs per arm, and is shown beside the same interval without them. This replaces ADR-011 s3's rule for Phase 6 only.
- **Builder violation:** a runaway price alone can cause one (a computed price that is not finite or out of range), so a builder violation does not void. This narrows 4c's DL-FLOOR item for Phase 6 only. The seed counts as diverged, under the rule above, and nothing is read until the hold "builder violation <arm>" is released, as for a fired trigger. A floor violation or an inconsistent estimator still voids.
- **On a void nothing is read.** The void run's numbers may be computed, marked void, only after the second attempt has been read.
- **Crash, input-check failure, analysis defect:** 4c's rules in `phase-4c-thresholds.md`, unchanged.

## Reading

- Intervals: percentile bootstrap, 10,000 resamples of seed pairs, seed 20261113. The Sharpe difference is recomputed inside each resample. Every cell shows its 95% and 98.75% interval.
- Wording per cell, from the 98.75% interval in `pnl_fund`: "In [cell], the frozen adaptive maker earned [more / less] than the best fixed width on the grid, by X [interval]", or "no difference shown". The sentence also gives each arm's own mean, because "earned more" can mean "lost less". It never appears without the other three cells. No pass or fail.
- "Holds in both markets" needs both cells of a field to have the same sign and 98.75% intervals that exclude 0. No trend in informed intensity.
- If E excludes 0 and `pnl_fund` does not, the cell still reads "no difference shown". The E row is reported beside it, not as a finding.
- `u` equals `pnl_fund` because eta = 0; the report says so.
- Also reported: E, each agent's own mean with its interval, Sharpe, max drawdown, mean squared inventory, volume share.
- **Stated with every result:** the intervals are conditional on one learning run per population; the baseline was selected on E and the learner trained on `pnl_fund`; the two regimes share learning episode seeds; the frequent dealer's parameters were measured with a focal maker at 10; the frequent regime's lag-20 trader loses money.

## What "learned field" means

Seats 5-7 are the frozen average mixes of one co-training run. That is ADR-006's definition, and it does not require an equilibrium. C and D are run and reported whatever 4c's checks say.

- The seats draw independently from their average mixes, so the field is a product of marginals. 4c's CCE-4 is about the joint play and does not certify this field even if it passes.
- 4c's CCE-4 reads "supports" and discriminates (attempt 1, 2026-12-24), so C does not need the label below for that reason. For D, if the reported selective check does not support, the text says "co-trained dealers, not shown to be near an equilibrium".
- The fixed-spread maker is outside the 12-strategy grid. If it wins in C or D, that is a profitable deviation outside the grid and does not contradict a CCE pass.
- The other three dealers learned against a dealer in seat 4 and do not adapt to the fixed-spread maker. The cell measures a one-seat replacement.
- Only seat 4 is compared. It was fixed before any mix was read, and the result is about that seat's mix.
- If 4c is void, C uses the mixes of its rerun. An ANCHOR failure or a step 8 failure goes to the user before any test seed is run.

## Edits after this commit

- 2026-12-24: the user's approval recorded in the status line; "before any run of either" corrected, because step 1c itself had run.
- 2026-12-24: LOOK, named in this section without a definition, defined as in 4c; before any 4c result was read.
- 2026-12-24: baseline widths of cells A and B filled in (14 and 19).
- 2026-12-24, after the advisor's review of the headline tool: trigger (a) reads "any of the 8 headline arms", where it said both "any arm" and "over the 8 headline arms".
- 2026-12-24, after the same review: a builder violation alone holds the reading and no longer voids, because a runaway price can cause it and a diverged run with no defect behind it is kept.
- 2026-12-24, after the same review: on a void nothing is read; the void run's numbers may be computed, marked void, only after the second attempt has been read.
- 2026-12-24, **after 4c's result was read** (this also holds for the three edits above): each cell's sentence carries both arms' own means, on the advisor's request, because seat 4 of N = 4 loses money. The CCE-4 condition is replaced by its outcome. No arm, seat, statistic, level or seed changed. The builder-violation edit follows the user's divergence rule of 17:43 and was asked for by the review of the tool's code, not by any result.
- 2026-12-25: baseline width of cell C filled in (64, from step 7's rule). The frequent half of step 7 was run before step 8, on which it does not depend.
- 2026-12-25: baseline width of cell D filled in (64, from step 7's rule). Step 8 failed for selective N4 on 200 seeds (spread stationarity) and passed its one repeat on 1,000 fresh seeds, a rule approved by the user before the repeat (ADR-012). Every statement of D's result says so.

- 2026-12-25, **after 4c's result and all selective learning payoffs were read, before any test seed**, from the advisor's pre-run review: the release rule of trigger (b); the "both markets" line says "more" or "less"; the sentences of C and D say that the rival is close to not quoting, and D's says that its market failed once; two statements added (seat 4 is not typical; n is set by A). No arm, seed, statistic, level or trigger limit changed.

## Final values (2026-12-25)

| Cell | sd of the paired difference (3,300-3,499) | n_power | Expected 95% half-width at n | Expected 98.75% half-width |
|---|---|---|---|---|
| A | 193,720 | 39,646 | 1,906 | 2,430 |
| B | 116,475 | 14,332 | 1,146 | 1,461 |
| C | 9,316 | 92 | 92 | 117 |
| D | 5,915 | 37 | 58 | 74 |

- **n = 39,700**, test seeds **1,000,000 to 1,039,699**, the same in every cell. If a void is declared: 1,100,000 to 1,139,699.
- Arms: `configs/phase6/headline_arms.json` (config, learn and mixes hashes of all ten).

## Predictions, before any test seed

Premises: mean payoff of each frozen strategy on its training seeds (episodes 1,000 on), 103,273 for the frequent FF learner, 53,377 for the selective one, -4,694 and 1,095 for seat 4 of the two N = 4 runs; the rivals' mean E on their tuning seeds, 28,980 (14), 5,291 (19), 4,246 (64) and 2,448 (64). The rivals were picked as the best of 24, so their tuning means are slightly high.

| Cell | Adaptive minus fixed, mean `pnl_fund` | Reading |
|---|---|---|
| A | +75,000 (80%: 68,000 to 82,000) | adaptive earned more (99%) |
| B | +49,000 (80%: 44,000 to 54,000) | adaptive earned more (98%) |
| C | -9,000 (80%: -9,700 to -8,300) | adaptive earned less (97%) |
| D | -1,300 (80%: -1,700 to -900) | adaptive earned less (93%) |

- "Holds in both markets": yes for the fixed field, and yes for the learned field with the opposite sign (90% each).
- In C and D the rival is close to not quoting, so "earned less" will mean that seat 4 would have done better by hardly trading.
- Triggers (a) and (c) do not fire (95%), LOOK contains 0 in all four cells (93%), no diverged run (90%).
- Trigger (b) is close: its limit is 75,549 in mean E, and cell A is predicted at about 75,000. **It fires with probability about 45%.** That would hold the reading for the advisor and would not be evidence of a defect by itself.
- Seat 4 is not typical of its field. It was the worst of four seats in 4c's evaluation (-4,802, the others 2,375 to 5,649) and the best of four in the selective check (1,096).
- In D the adaptive maker is expected to make money and still earn less than its rival. On the tuning seeds only widths 48 and 64 earned more than about 1,100.
- n is set by cell A, so C and D resolve gaps near 100 tick-shares. Excluding 0 there does not mean that the gap is large.
