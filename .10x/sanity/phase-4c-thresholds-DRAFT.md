# Phase 4c checks: definitions and thresholds (DRAFT, not in force)

**Status:** draft 5, 2026-12-23 (advisor reviews 5 to 8 applied; delta and E confirmed by the user on 2026-12-23). Drafts 1 and 2 preceded every 4c run. delta, the levels, the gated family and its pass limits are unchanged since draft 2. Integrity rules were added: divergence in draft 3, the evaluate/deviations tie and the learning-episode void in draft 4. The concentrated-play rule of check 3b was added in draft 5, after the pilots and before any learning run, from a design argument and no result. It can only loosen the reading. Before draft 4 the distinctness, stability, pilot and timing runs were made; none of them shows a mean payoff, and only the pilots' sds, extrema and estimator are read here. The final file is `.10x/sanity/phase-4c-thresholds.md`, committed alone before the first learning run (ADR-011 s7). The draft has a different name on purpose: the runner's evaluate and deviations modes unlock when the final file exists.
**Definitions:** ADR-011 s5, s7. This file fixes the numbers.

## Fixed inputs

- delta, the gated family, the reading rules and the void rules: this file, set now.
- Estimator: **pnl_fund** for every run (`pilot_select`, statistic +0.0717). S: FF 282196.4119825292, N = 4 178777.82355361435, N = 2 134321.17772765877, N = 1 218809.7984820021. L: FF 1, N = 4 2, N = 2 3, N = 1 4. eta = 0. Config hashes: FF 7ca7438b112d60dd, N = 4 61ce61a2c648785c, N = 2 3bfb012c2e2a64a8, N = 1 fd18eecf8f931559.
- **E = 40,000** episodes for every run (the cap; user, 2026-12-23), episode seeds 60,000-99,999.
- Learn files: `configs/phase4c/learn/`. Learn hashes: FF 91e7e3355dfe2ff6, N = 4 2b3422dffc116836, N = 2 908a0841db74ed22, N = 1 aa7676b7eff70a63.
- Evaluation-analysis commit: d79cb892902e09d0bad3c7065d67a2e38f5e98ee (its `python/`).
- S and the learn hashes are those of the first learning runs. If ADR-011 s5's clip rule resets S for a run, the new S and learn hash are recorded in decisions.md before that run restarts, and replace the values here for that run. This file is not edited.
- No reading depends on the regret bound. At E = 40,000 the worst-case bound sqrt(12 / E) x S is 4,890 (FF), 3,100 (N = 4), 2,330 (N = 2) and 3,790 (N = 1) tick-shares, while no |u| exceeds the pilot's largest. An "against" or "inconclusive" item is not excused by it.
- n = 200: seeds 51,200-51,399, 10,000 steps, for every population and mode.

## Intervals

- The unit is the seed. Paired differences are per seed.
- **Checks 3 and 3b use one-sided Student-t bounds on the per-seed d_k (df = 199).**
  - Upper bound: level 0.0125 per (seat, k) pair, no Bonferroni. The largest of the individual upper bounds is a valid upper confidence bound for max_k E[d_k]: it fails only if the bound of the true maximiser fails. The upper bounds jointly bound only the population maximum; no simultaneous claim is made about a single k or a single seat.
  - Lower bound: level 0.0125 / (12 N) per pair (Bonferroni), because any one of them can trigger "against".
  - The non-gated check 3 populations use the same levels, labelled "not in the family".
  - Why t: one method serves both bounds, and at the Bonferroni level (2.6e-4 one-sided at N = 4) 10,000 bootstrap resamples leave two or three in the tail.
  - The cost of t is skewness, so the sample skewness of d_k and the percentile-bootstrap upper bound at the same one-sided 0.0125 level are reported for each pair, and **"supports" requires both upper bounds, t and bootstrap, to be <= delta for every pair**. If only one is, the item reads "inconclusive".
- Every other interval: the percentile bootstrap of 4a and 4b (10,000 resamples of seed indices, seed 20261113).

## The tolerance delta

**delta = 5,000 u units (tick-shares per 10,000-step run), in every population.** Confirmed by the user on 2026-12-23.

- It is just under a fifth of 28,038, the gain that the best fixed-width deviation made against 4a's tuned field (out of sample). So "supports" means a deviator gains less than a fifth of what it could take from a field already known not to be an equilibrium.
- It is about 5% of what 4b's dealer earned in edge (102,196). At N = 4 a dealer will probably earn less, so the same delta is a larger fraction there. The ratio of epsilon to the seat's mean payoff is reported beside every reading.
- It is not adjusted after the pilot, although the pilot's sds will show how much power it leaves. **Forecast from the pilot sds only** (pnl_fund, uniform play by the others, n = 200, 2.258 x sd / sqrt(200); median over the strategy pairs, maximum in brackets): fixed field 780 (1,010), N = 4 970 (1,850), N = 2 1,140 (1,610), N = 1 1,450 (2,500). If the sds under the learned mixes are similar, delta is resolvable in every population. The forecast covers evaluation noise only, not how far learning has converged. An inconclusive item can come from gains near delta, larger sds than forecast, a zero-variance d_k that the concentrated-play rule does not clear, or the t and bootstrap bounds disagreeing; the report says which. An inconclusive item is not a pass.
- **Vacuity check.** If a seat's 12 payoffs differ by less than delta, any mix passes. So from the same runs, for each seat i, D_i = max_k mean u_i(k) - (1/12) sum_k mean u_i(k), the gain over uniform play by seat i with the others unchanged, is reported beside every reading. If D_i <= delta for every seat of the item, a pass is reported as "supports, not discriminating: uniform play by any one seat would also pass", and no claim about learning or equilibrium is based on it. Pass or fail does not change.

## Gated family (m = 4, each item at alpha = 0.05 / 4 = 0.0125)

alpha / 4 is not needed for the claim that all four pass; it controls each item's own claim, as in 4b. The payoff of FF-BR, CCE-4 and CCE-2 is u under the run's selected estimator at eta = 0.

| Id | Statistic | Pass if |
|---|---|---|
| FF-BR | Check 3, fixed field: d_k for the learner at seat 4 | every upper bound <= delta |
| CCE-4 | Check 3b, N = 4: d_k for the 48 (seat, k) pairs | every upper bound <= delta |
| CCE-2 | Check 3b, N = 2: d_k for the 24 (seat, k) pairs | every upper bound <= delta |
| HS-4 | Check 4, N = 4: gamma_bid and gamma_ask, means over eligible seeds | both one-sided upper bounds (0.0125 each, percentile bootstrap) < 0 |

- FF-BR, CCE-4 and CCE-2 each read "supports", "against" (some Bonferroni lower bound > delta) or "inconclusive". Only "supports" passes. The zero-variance and structural-identity rules are ADR-011 s7's. Check 3b's concentrated-play rule is also there: the pair's upper bound is 2 B (1 - p_k) and must be <= delta like any other. With B = S that means 1 - p_k <= 1.39% at N = 4 and 1.86% at N = 2. Otherwise the item is "inconclusive".
- HS-4 needs at least 190 eligible seeds on each side. With fewer it is unevaluable and fails.
- FF-BR is the end-to-end test of the learner: the environment is stationary there, so "against" means too few episodes (the average mix still carries early, near-uniform play), a defect, or a non-stationarity we missed. "Inconclusive" is read as in the forecast paragraph above.

## Definitions for checks 4 to 6

- **Window:** steps 1,001-10,000, as 4b's gated statistics (burn-in 1-1,000). The payoff u covers all 10,000 steps, as learned.
- **Mean quoted spread:** ask minus bid, averaged over dealer-steps on which the dealer posts both sides. The share of one-sided dealer-steps is reported.
- **Eligible seeds:** at least 190 for each N pair of check 5 and for check 6; otherwise "not resolved".

## Reported, not gated

- **Checks 1 and 2:** as defined in ADR-011 s7. They are training diagnostics on one learning seed.
- **Check 3 at N = 4, 2, 1:** the product-of-marginals diagnostic, with the same three-way reading.
- **Check 4 at N = 2**, and the rank-share form at both N.
- **Check 5:** per-seed differences in mean quoted spread and in m_0, N = 1 to 2 and N = 2 to 4, with unadjusted 95% intervals, labelled descriptive. Each reads "falls", "rises" or "not resolved".
- **Check 6, N = 4:** the 95% interval of m_0 against 0.5 tick. Entirely above reads "above the competitive benchmark", entirely below reads "at or below it", otherwise "not resolved". It is not gated because the spec says either answer is worth reporting. The spread form, also reported, uses 2a + 1 with `a` the V-based adverse component per share of the dealers' window fills (ADR-007), not the dealers' own estimate, which is shown in the detail only. Every reading carries ADR-011's stated bias from the coarse f grid, and the mass on f = 1, join and behind.
- Checks 3 and 3b at eta(b) = 63.4, and under the unselected estimator.
- **No difference from the focal baseline B10, paired or unpaired, is formed or quoted in 4c.** That comparison is Phase 6's headline and belongs on test seeds.
- The learners' `inventory_fund` per population, with a 95% interval (about 0 with no leak).
- ANCHOR, CAPSHARE and ST3 in each frozen population. An ANCHOR failure, or an ANCHOR that cannot be evaluated, goes to the user before Phase 5; the gated items are still read, labelled "population not anchored".
- **LOOK.** One statistic per evaluate population: 4b's per-seed LOOK total (all fills) summed over that population's learner seats. Four populations, Bonferroni k = 4, two-sided at 1 - 0.05 / 4. An interval that excludes 0 goes to the advisor before any reading. If a test then shows a simulation defect, the attempt is void. Otherwise the readings stand, labelled "LOOK flagged, no defect found". There is no replication run.

## Integrity (zero tolerance)

- Every engine run, every mode: status Running at step 10,000; `maker_marketable`, `rejected_orders` and `rejected_cancels` 0; CONS-T; the reproduce check; not diverged (ADR-011 s3: no builder violation, every estimator consistent, |reference - fundamental| at most 1,000 ticks at every step).
- Evaluate runs (full logs) also: the gap recomputed from `market.csv`, CONS, BOOK, MK4, CAP, INF-PX, PAR, ACCT, DL-POST, DL-FLOOR and DL-EST as in 4b, for every dealer seat.
- ADR-011 s7 treats a rejected order as a per-seed matter for check 4. This file governs: any rejected order is an integrity failure.

- Evaluate and deviations-frozen draw the same profile on each seed, so each learner's edge and final PnL must be equal in both, bit for bit.
- A halted, diverged or non-reproduced learning episode voids the attempt that uses the run (ADR-011 s3).

## Void, missing seeds and crashes

- **Void:** any integrity failure in any population or mode voids the **whole attempt**, because every population shares the core and the dealer code. The numbers are reported, marked void. The defect is fixed with a test that fails first. The rerun repeats every population and mode on 51,400-51,599, added to `configs/seeds.json` in its own commit.
- **What a simulation fix repeats.** If the fix changes any byte of the simulation outputs, learning outputs included, then before the rerun these are repeated: REPRO (intended differences recorded), distinctness, the pilot, and the learning runs from episode 0 with the same L, E and lambda, with their accepted hashes. S and the estimator are re-derived by the same rules. This is the only exception, after the reserved block is seen, to "S does not change". delta, the grid and the family never change.
- **A defect found after the attempt, by any route,** is a simulation defect if its fix changes any byte of the simulation outputs, learning outputs included; it voids the attempt. This is shown by a test that fails before the fix or on plumbing seeds, never on the attempt seeds. Every other defect is an analysis defect.
- **Crash rule, which takes precedence:** a job that exits non-zero or is killed is rerun whole, on the same seeds with the same build and inputs, if none of its output was read; if any was read, it is a void. "Read" means opening any file that holds a payoff, quote, trade or statistic; exit status, console progress and file counts are not reading. The partial output is kept, and every seed it completed must be byte-identical in the rerun; a difference is an integrity failure.
- **Missing or unreadable output from a job that reported success** is an integrity failure. A single seed is never rerun or dropped.
- **Input-check failure** (wrong hash, incomplete file) found before any statistic is computed: rerun the same seeds with the correct input, recorded in decisions.md.
- **Analysis defects** (the simulation outputs do not change) are fixed with a test that fails first and recomputed on the same outputs. The corrected value decides, and the earlier value is reported beside it. This does not void.
- If the rerun is also void, 4c stops and goes to the user.
- **Release:** if the attempt is not void, 51,400-51,599 is released to later phases at the phase-4c merge.

## Preconditions for the attempt

Recorded in decisions.md before any run on 51,200: REPRO against 6fd9e51; every learning run finished and its accepted learn hash; predictions for every gated item with their premises; the evaluation analysis committed, tested, rehearsed and advisor-reviewed; the `learning` analysis (checks 1 and 2) completed on all four real learning runs. One clean commit builds the runner for learning, evaluate and deviations. If a void's fix changes no simulation byte, learning is not repeated and its commit differs; in that case the analysis first gets an explicit expected learning commit, tested and recorded in decisions.md.

## Reading, fixed now

- **Order of computation:** integrity, LOOK and the too-good triggers are computed and printed first, alone, before any gated number. If LOOK or a too-good trigger fires on an attempt that is not void, the analysis stops there. It continues only with the advisor's decision, given by reference, and only for that same held run. The verdict rule does not change.
- The phase verdict is the gated family plus integrity. Items are reported one by one; no combined "equilibrium" claim is made unless both CCE items pass and both discriminate (the vacuity check). The wording is then: "an approximate CCE of the 12-strategy game at tolerance delta, conditional on one learning run". It is not a Nash equilibrium and says nothing about strategies outside the grid.
- A failure or an inconclusive item is reported as found. There is no attempt 2, and E, S, lambda, the grid and delta do not change after the reserved block is seen.
- **Too-good triggers,** each sent to the advisor before any reading:
  - (a) the fixed-field learner's mean edge above 130,000 (4b's D earned 102,196 and D0 112,967). Only the learner's own level is read. The 130,000 was set on 4b's dealer, whose sigma half-life was 100; 4c's dealer differs (ADR-011 s1), so the trigger is a prompt to look and not a calibrated bound.
  - (b) the learners' pooled V-based adverse part per share, s (V_t - c_t), at or above 0 in any population.
