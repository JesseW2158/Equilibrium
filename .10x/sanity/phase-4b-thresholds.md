# Phase 4b sanity checks: definitions and thresholds

**Status:** fixed 2026-12-01. ADR-010 (accepted, revision 3, plus the clarifications of 2026-12-01) fixes the definitions. This file fixes the numbers. It was revised after advisor reviews 4 (CHANGES REQUIRED: 7 blocking and 11 non-blocking items, all applied) and 5 (confirmation: 2 blocking and 6 non-blocking items, all applied), then approved in review 6; see the record `.10x/reviews/phase-4b-advisor-reviews.md`. It is committed alone before any run on a reserved block, and it is never edited after one. A failure is reported as it is (hard rules 6 and 7).
**Spec:** section 7, Phase 4b. ADR-003, ADR-004, ADR-006 (note 2026-11-26), ADR-007, ADR-009 and ADR-010.
**Inputs fixed before this file** (decisions.md, 2026-12-01):
- the measured parameters (1,000-1,199);
- f_high = 2 (1,200-1,299);
- the B10-off sd of the A-NULL statistic, 0.140574;
- n = 200.

## Seeds

| Use | Seeds | Mode |
|---|---|---|
| Measurement and power (done) | 1,000-1,199 | measure |
| Distinctness (done) | 1,200-1,299 | shadow |
| LOOK replication, only if triggered | 1,300-1,399 | replicate: LOOK only, for the flagged units; requires the attempt report's recorded `look_flags` |
| Plumbing and timing | 1,900-1,999 | plumbing: integrity pass/fail counts and timings only |
| Gate attempt 1 | reserved 51,000-51,199 (n = 200) | gate |
| Void rerun, only after a recorded fix | reserved 51,200-51,399 | gate |

- The analysis uses the shared seed module (`seeds.py`) and refuses any other range for each mode.
- **Which configs each mode accepts:**
  - Measure accepts only B10 and B10-off. Shadow accepts only B10.
  - A config with a `competitive_dealer` seat is accepted in only four cases:
    - replicate mode on 1,300-1,399, with the recorded flag;
    - plumbing on 1,900-1,999;
    - gate mode on 51,000-51,199;
    - gate mode on 51,200-51,399, only after a void fix recorded in `decisions.md`.
- **Plumbing mode** fits ADR-010 s8 ("no statistic") read together with s4, which allows integrity, timing and the floor counter on 1,900-1,999.
  - ACCT and DL-ANULL-TIE compute their values internally and print pass/fail only.
  - Plumbing writes to a directory the tool owns. It prints only pass/fail counts and timings, and deletes the per-seed outputs when it finishes, because the runner writes `summary.csv` and the `dealers` object for every dealer run.
  - One earlier 300-step plumbing check on seed 1,900 is disclosed in `decisions.md`.
- It always refuses 1,000,000 and up, and 50,500-50,999.
- If attempt 1 is not void, 51,200-51,399 is released to later phases.

## Setup, fixed now

- **Configs:** `configs/phase4b/` as committed at 2f36d34 (unchanged when this file is added), checked by canonical hash.
  - D, D0, B10 and D-off run with `--log full`.
  - B12 runs with `--log summary`.
  - B10-off is not run in the attempt.
- **Steps:** 10,000. Windows as in Phase 2 to 4a: burn-in is steps 1-1,000, A is steps 1,001-4,000, B is steps 7,001-10,000.
- **Focal seat:** index 4 (the fifth seat; agent_id 5) in every arm.
- **Input checks.** The analysis refuses to evaluate otherwise:
  - every hash equals the committed one, including B10-off's, which is checked although it is not run;
  - B10's hash equals TC_10's, and B12's equals TC_12's (3f92fb21b94cd0a8, also in 4a).
  - The expected canonical hashes (`config_hash` in `run_meta.json`, at 10,000 steps, configs at 2f36d34), written here so the check does not depend on the files on disk:

    | Config | config_hash |
    |---|---|
    | D | f3a40d3b36b5422d |
    | D0 | a0cfe3fe091cf16a |
    | D-off | 1bfbef5906273592 |
    | B10 | 244d9613af5306e2 |
    | B12 | 3f92fb21b94cd0a8 |
    | B10-off | 80c2aafb885e0ccd |
    | TC_10 (4a) | 244d9613af5306e2 |

    These were read from one plumbing run per config on seed 1,900 with `--log summary`. Only `config_hash` was read, and the outputs were deleted.
  - D and D0 differ from B10 only in the focal seat;
  - D-off differs from B10-off only in the focal seat;
  - D0 differs from D only in `skew_multiplier` = 0;
  - D-off differs from D only in the informed seats' `entry_threshold_ticks` = 10000 and `exit_threshold_ticks` = 0;
  - B12 differs from B10 only in the focal `half_spread_ticks` = 12;
  - every arm has the same 200 seeds.
- **Bootstrap,** as in 4a:
  - a percentile bootstrap with 10,000 resamples of seed indices and seed 20261113;
  - `metrics.bootstrap_ci`;
  - paired differences use the same resampled indices;
  - ratios of sums are recomputed inside each resample.
- **Bounds.**
  - A one-sided upper bound at level 1 - alpha is the (1 - alpha) quantile of the resampled means. With `metrics.bootstrap_ci`, it is the upper end of the equal-tailed interval at level 1 - 2 alpha.
  - The achieved half-width is the upper bound minus the point estimate.
  - The gated family uses alpha = 0.05 / 3 for each item.
  - Two-sided reported intervals are 95%, unless stated otherwise.
- **Accounting tolerance:** as in 4a.
- **The A-NULL instrument.** Invoked as `dealer_tools measure --h 10 --w 10 --burn-in-from 501 --volume-memory 1000`.
  - On reserved seeds it runs only in its gate path. That path accepts only 51,000-51,399, and only these run directories, by `config_hash`:
    - D-off's, for the A-NULL statistic and DL-ANULL-TIE;
    - D's, for the A-NULL extras and DL-ANULL-TIE;
    - D0's, for DL-ANULL-TIE only.
    Every other hash is refused.
  - Outside the gate path, the tool refuses a config with a dealer seat unless `--plumbing` is given and the seed is in 1,900-1,999. In plumbing mode the driver captures that output in memory, never prints or keeps it, and reports DL-ANULL-TIE as pass/fail only.
  - The analysis refuses any output whose recorded h, w or burn_in_from differ.
  - "t >= 501" is the estimator's burn-in (ADR-010 s6). It is not the window burn-in 1-1,000.
- **Missing output.** A seed with missing or unreadable output fails MK4, so the attempt is void; a single seed is never rerun. An input-check failure found before any statistic is computed reruns the same seeds with the correct configs, recorded in `decisions.md`. These are the only reserved runs allowed before the analysis evaluates.

## Preconditions for the attempt

These are recorded in `decisions.md` before any run on 51,000. The gate analysis refuses to run without them.
- **REPRO**, as in ADR-010 s9: configs `phase3_f`, `T` and `TC_10`, seeds 1-10, `--log full`, against faba345, at the attempt build. Its commit is recorded.
- **Predictions** for every gated item.
- **The gate analysis commit:** the analysis is committed and tested before the attempt.

## Integrity (zero tolerance; scoped by log mode as in 4a)

Full-log arms (D, D0, B10 and D-off), every seed:
- CONS, BOOK, MK4, CAP, INF-PX, PAR and ACCT (all parts, with the dealer counted as a maker in ACCT's Python E tie);
- LOOK;
- the DL items below.

Summary-log arm (B12), every seed:
- MK4, CONS-T, and ACCT's runner parts.

| Id | Statistic | Pass if |
|---|---|---|
| CONS, BOOK, MK4, CAP, INF-PX, PAR, ACCT, CONS-T | as in the 4a thresholds file | as in 4a |
| LOOK | Per focal seat: in D, D0 and D-off the dealer, in B10 the fixed maker (k = 4). The per-seed total is `sum over its fills with t + 10 <= T of s q (V_{t+10} - V_t)`; take the CI of the mean over seeds, Bonferroni k = 4. | every CI contains 0 |
| DL-POST | Rows of `trades.csv` whose incoming agent is the dealer (D, D0, D-off) | 0 in every seed |
| DL-CROSS | Implied by MK4 (`maker_marketable` = 0) and BOOK. Reported as their conjunction, not computed separately. | MK4 and BOOK pass |
| DL-INERT | In D-off, each inert informed seat's (indices 0-2) `fills` at step T in `agents.csv` | 0 in every seed |
| DL-FLOOR | From the `run_meta.json` `dealers` object: `floor_violations` and `builder_violations` | 0 in every seed and arm |
| DL-EST | From the `run_meta.json` `dealers` object: `estimators_consistent` | true in every seed and arm |
| DL-ANULL-TIE | In D, D0 and D-off: the `a_dealer_timing` sums of `dealer_tools measure` (`burnin_sum_value_shares / burnin_sum_shares`), against `raw_markout_mean_after_burnin` in `run_meta`. Both must be null, or `|x - y| <= 1e-9 * max(1, |y|)`. | every seed |

## Gated family (m = 3, each one-sided at alpha = 0.05 / 3)

`mean_sq_inventory` of a seat in a seed is the mean of `q_t^2` (in shares) over steps 1,001-10,000, where `q_t` is the seat's inventory in `agents.csv` at the end of step t. This is not the runner's `summary.csv` column of the same name, which covers every step. That column is reported beside it for the same contrasts, and is not gated.

| Id | Statistic | Pass if |
|---|---|---|
| INV-SKEW | per seed, `mean_sq_inventory` of the focal seat, D minus D0 | one-sided upper bound < 0 |
| INV-BASE | per seed, `mean_sq_inventory` of the focal seat, D minus B10 | one-sided upper bound < 0 |
| A-NULL | per seed, in D-off: the raw volume-weighted mean of the markout observations with t >= 501 and t + h <= T. This is set `a`'s `burnin_sum_value_shares / burnin_sum_shares` from `dealer_tools measure`. The statistic is the across-seed mean. | one-sided upper bound <= **0.25 ticks** (0.5 / f_max, f_max = f_high = 2) |

- **A-NULL seeds with no observation after burn-in:** excluded and counted. If more than 1% of seeds (more than 2) are excluded, A-NULL is unevaluable and fails.
- **INV-BASE reading rules, all reported with the result:**
  - The focal seat's volume share of the four makers' traded shares in D and in B10, over steps 1,001-10,000 (from the change in cumulative `volume` in `agents.csv`), as a mean over seeds with a 95% CI. If D's point estimate is below B10's, a pass reads "consistent with Ho-Stoll, confounded by lower volume".
  - D's `limit_binding_share`, the mean over seeds of the `dealers` value, which covers every act. If it is above 0.01, a pass reads "confounded by the inventory limit".
  - B10's share of steps 1,001-10,000 with `|q| > 990`.
- **Power,** stated now: the expected A-NULL half-width at n = 200 is about 0.021 ticks. If the achieved half-width is above 0.125, the power estimate was wrong, and that is reported.

## Reported, not gated

- D minus B10 and D minus B12, paired by seed (95% CI), for the focal seat. In `pnl_fund` (runner `final_pnl_fund`) and in the edge E (runner `edge_fund`), plus each arm's level. Reported whatever it is.
- **Too-good triggers.** Each one triggers an advisor review before any reading, and stops nothing else. The direct checks against a leak are LOOK and ACCT.
  - **(a)** The point estimate of D minus B10 above **+28,038**, in E or in `pnl_fund`.
    - +28,038 is 4a's OOS-G: the out-of-sample E gain of the best fixed-width deviation over T, made by TC(10).
    - B10 already holds that gain, so this trigger fires when D gains about twice the best fixed-width gain over the field.
  - **(b)** D's pooled V-based adverse part per share, `s (V_t - c_t)` from the ADR-009 s6 decomposition, is at least 0. Every 4a maker was between -4.8 and -21.
- Reported: D's `inventory_fund`, as a mean with a 95% CI. With no leak its mean is 0.
- D's pooled m_0 and its decomposition, `s (c_t - p) + s (V_t - c_t)` (ADR-009 s6). D's own m_0 against the market-wide `a`, which is the limitation of carry-forward (iii).
- The bias of D's `a` (its final EWMA, and the raw mean after burn-in) against the V-based adverse part of D's fills.
- The volume share of the focal seat in every arm.
- From `dealers`, mean over seeds, in D, D0 and D-off: `floor_binding_share`, `fallback_share`, `limit_binding_share`, `small_rival_share`, `fractional_shift_share`, `sigma_mean` (against the prior 3.168 and against D0), and the q05/q50/q95 of `kappa` and `|shift|`.
- A-NULL extras: D's raw statistic (the same definition, on D's logs), the ratio of D-off's to D's, and the raw sign.
- **POP-D,** on D and D0: ANCHOR, CAPSHARE and ST3, with the Phase 3 definitions (ANCHOR-F, CAPSHARE, ST3-F) and bands. An ANCHOR failure goes to the user before 4c.
- **B10 against TC(10)'s 4a value:** the focal seat's `pnl_fund` and E. This row is unpaired (seeds 51,000-51,199 against 50,300-50,499), so it uses a Welch 95% interval. The two are the same config, so an interval that excludes 0 is an unexplained result and goes to the advisor. These are two 95% tests (`pnl_fund` and E), so with nothing wrong one of them excludes 0 about 10% of the time. A single exclusion is not evidence of a defect; it is sent to the advisor and stops nothing.

## Reading, fixed now

- **Void:** a failure of CONS, CONS-T, BOOK, MK4, CAP, INF-PX, PAR, ACCT, DL-POST, DL-INERT, DL-FLOOR, DL-EST or DL-ANULL-TIE is a bug, not a result.
  - The attempt is void. Its other numbers are reported and marked void.
  - The bug is fixed with a test that fails before the fix, and recorded.
  - At the fixed build, before any run on 51,200-51,399, rerun: REPRO, the measurement (1,000-1,199) and the shadow distinctness (1,200-1,299).
  - If params.json or f_high changes, re-derive everything by the same rules and record it, then recommit the configs, all before the rerun.
    - The values in `decisions.md` then replace this file's bold numbers by rule, since this file is not edited.
    - If n changes, it follows the ADR-010 s6 rule, including the user's confirmation for any n above 200. The void block is then 51,200 to 51,200 + n - 1, and the seed guards are updated in a recorded commit before the rerun.
    - LOOK replication in a void rerun reuses 1,300-1,399.
  - If the rerun is also void, 4b stops and goes to the user.
- **A defect found after the attempt, by any route** (the INV-SKEW bug hunt included). There is one test for which kind it is:
  - **A simulation defect** is one whose fix changes any byte of the simulation outputs: `trades.csv`, `market.csv`, `agents.csv`, `summary.csv` or the `dealers` object. That covers the core, the runner and seat construction.
    - The change is shown by a test that fails before the fix and passes after, or by rerunning the fixed build on plumbing seeds. It is never shown on the attempt seeds.
    - It is recorded in `decisions.md` with the commit, and it voids the attempt, which then follows the void path.
    - D, D0 and D-off share the dealer code, so it voids all three gated items, not only one.
    - If the void follows a failed gated item, the rerun report says so.
  - **Every other defect is an analysis defect,** `dealer_tools measure` included.
    - It is fixed with a test that fails first, and the analysis is recomputed on the same outputs.
    - **The corrected value decides the verdict.** The value before the fix is reported beside it.
    - It does not void the attempt.
- **LOOK replication:** a LOOK CI that excludes 0 is flagged.
  - For each flagged unit (the same arm and focal seat), LOOK is recomputed on 1,300-1,399 (n = 100), in replicate mode, as a 95% percentile CI, with no Bonferroni.
  - If it excludes 0 on the same side, the flag replicates and the attempt is void.
  - A simulation defect, as defined above and shown by a test, allows the void rerun on 51,200-51,399. Without one, 51,200-51,399 is not used and is held for the user's decision, and 4b goes to the user.
  - Otherwise the flag is a false alarm: LOOK counts as passed and is reported as "flagged, not replicated".
- **Gated items:** the readings are those of ADR-010 s6.
  - INV-SKEW fails: a bug hunt first. With no defect found, it is reported as found.
  - INV-BASE fails while INV-SKEW passes: reported as found, with the volume share and the limit share.
  - A-NULL fails: reported with the floor-binding share and f_high = 2.
- **No attempt 2.** No parameter, grid value or threshold changes after the reserved block is seen. Phase 4b's verdict is the gated family plus integrity. The PnL rows are reported whatever they are. A failure not explained in one pass goes to the advisor.
