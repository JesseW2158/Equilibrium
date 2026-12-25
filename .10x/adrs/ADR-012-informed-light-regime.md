# ADR-012: The selective regime for Phase 6 (first called "informed-light")

**Status:** Accepted (2026-12-24; advisor reviews 1 to 3 applied). **User decision, 2026-12-24: four cells,** both fields in both regimes. The light regime's learning runs start only after 4c is finished and the makers are refitted.
**Decision 1's result: L5, entry threshold 12 ticks** (`configs/phase6/light_L5.json`). Round 1 (2026-12-23): none of L1 to L4 qualified, all failing condition 1 only. The user then approved one more candidate, L5, chosen after seeing that table; it met all four conditions on fresh seeds 3,500-3,699 (2026-12-24): 0.535 of T's informed volume, 1.32 times T's distance from V. See `.10x/sanity/phase-6-light-selection.md`. Written while 4c's learning runs were going, before any 4c payoff, mix or regret was read.
**Names (user decision, 2026-12-24).** The regimes are **frequent** (population F, entry 3 ticks; "heavy" below and in code) and **selective** (L5, entry 12 ticks; "light" below and in code). L5 was selected as "light" on informed **shares**. Afterwards, informed trading in it was found to cost the other accounts 25% more in total, not less (C ratio 1.25 [1.24, 1.26]; `.10x/sanity/phase-6-light-tuning.md`). The rename came after the fixed-maker tuning matrix was read, and before any 4c payoff, mix or regret was. Every write-up says this.
**What Phase 6 may claim from two regimes:** whether the headline holds in two different informed markets. Not a trend in informed intensity: there are two points, and volume, cost per share and distance from V all differ between them.
**Spec:** sections 1 (done means, 1), 2 (C10), 6. **Closes:** the open item of ADR-006 (note of 2026-11-26) and ADR-009.

**Already known when this was written:** two of the candidates below use trader parameters from Phase 3's path-B grid (seeds 601-700, one maker at half-spread 2). L3 is b05: ANCHOR 0.049 [-0.044, 0.141], a pass. L4 is b03: 0.056 [-0.040, 0.153], a fail at n = 100. The candidate order was chosen knowing this. L1 and L2 have never been run, and none has been run with four makers.

## Context

ADR-006 asks for the headline comparison in four cells: two fields (fixed, learned) by two regimes (informed-heavy, informed-light). Everything so far was built in population F, the heavy regime: three informed seats with lags 0, 5 and 20, entry 3 ticks, order size 10, participation limit 0.5, cap 10,000 each.

A single informed seat (P-on) does not hold the price near V: ANCHOR d is 0.581, against 0.63 for no anchoring, and 102 of 200 seeds hit the inventory cap (DX-1). By C10, the inventory needed to track V grows with time. A light regime must reduce **activity** and keep the cap.

## Decision 1: the light population

F with one change, applied to all three informed seats alike. Seats, lags, caps, exit threshold, noise, market and the institutional trader stay as they are.

**Candidates, in this order:**

| Id | Lever | Value (F has) |
|---|---|---|
| L1 | entry threshold | 6 ticks (3) |
| L2 | entry threshold | 9 ticks (3) |
| L3 | participation limit | 0.25 (0.5) |
| L4 | order size | 5 (10) |
| L5 (added 2026-12-24 by the user, after round 1) | entry threshold | 12 ticks (3) |

**Arms:** four fixed-spread makers at 16 with each candidate, and the heavy reference **T** (`configs/phase4a/T.json`, the same makers). Seeds 2,000-2,199 for every arm, 10,000 steps, paired by seed.

**Selection rule, fixed before any run.** The first candidate that meets all of:
1. **Lighter.** Mean informed shares traded per seed (each trade counted once, steps 1,001-10,000), candidate over T, with the ratio recomputed in each paired resample: the upper end of the 95% interval is at most 0.6. The 0.6 is a convention. It is fixed here and tied to no payoff.
2. **Anchored over time.** ANCHOR with Phase 3's definition and bound (upper end at most +0.15), and CAPSHARE below 0.5 for each informed seat.
3. **Close to V in level.** ANCHOR is a late-over-early ratio, so a uniformly loose price passes it. Therefore also: the log ratio of mean abs(ref - V) over steps 1,001-10,000, candidate over T, paired by seed: the upper end of the 95% interval is at most ln 2. The 2 is a convention fixed before any run. The known bad case would fail it: P-on's 42 ticks is about 4.5 times F's 9.4, both with one maker at 2.
4. **Stationary.** ST1, ST2 and ST3 with Phase 3's definitions and thresholds. T passes ST3 (pooled 0.9993), so there is no reason to exempt it here.

Integrity items (CONS, MK4, CAP, INF-PX, PAR) must pass in every arm. **If no candidate qualifies, the table goes to the user.** This is a real possibility: the net inventory needed to follow V does not shrink with a higher threshold, so the cut comes only from fewer round trips. No candidate is added after the runs are seen without the user's decision.

**Reported:** the achieved ratio, which is quoted wherever "light" is used; the informed share of volume; informed volume by seat; mean abs(ref - V) in quiet and stressed steps beside T's.

**No maker number is read:** no PnL, edge, spread or volume of a maker. The tool cannot compute one, and a test enforces that, as in Phase 3's explore mode.

**What "light" means.** Less informed volume with unchanged information. It is not a claim that the regime is easier for a maker: with entry at 6 or 9 ticks, each informed trade is at least that much better than the trader's own signal, so each one may cost the maker more.

## Decision 2: what is repeated in the light regime

ADR-006 requires the baseline to be tuned in the field and regime it is tested in. Both sides are refitted, in this order:

| Step | Rule from | Seeds |
|---|---|---|
| 1. Field width w* and the focal fixed-spread baseline | ADR-009 s4, same grid, estimator E and edge rule (extend to 48, then stop) | 2,200-2,399 |
| 1c. The focal baseline's grid gap (added 2026-12-24) | see below | 2,200-2,399 |
| 1b. Re-check of the refitted fixed field against T, before any learning time is spent on it | Decision 1, conditions 1 to 4 | 3,300-3,499 |
| 2. Dealer parameters (beta, gamma, sigma and a priors) | ADR-010 s4; the arm is three makers at the new w* and the new focal best response | 2,400-2,599 |
| 3. Distinctness | ADR-011 s1 | 2,600-2,699 |
| 4. Stability test | 4c's limits | 2,700-2,799; its short learning runs on 1,950-1,999, as in 4c |
| 5. Pilot, for the scale S only | ADR-011 s5 | 2,800-2,899 |
| 6. Learning: fixed field and N = 4 | ADR-011 s3, E = 40,000, L = 5 and 6 | episodes 60,000-99,999 |
| 7. Fixed-spread baseline against the **learned** field, in **both** regimes | ADR-009 s4: one fixed-spread focal seat, three frozen dealers | 2,900-3,099 light, 3,100-3,299 heavy |
| 8. Re-check of the two dealer populations: light fixed field against 4c's FF, light N = 4 against 4c's N4, with frozen mixes. After 4c's verdict is final | Decision 1, conditions 1 to 4 | 3,300-3,499 |

- **A failure of any of conditions 1 to 4 in step 8 goes to the user** before Phase 6's first test run. The population is chosen with makers at 16, and the makers then change. The two steps share a seed block because neither selects anything. Fixed before the runs (2026-12-24): a diverged run is refused, not analyzed; an integrity failure in either arm stops the step; 4c's own population is the reference and does not gate, but if it fails condition 2 or 4 the user is told.
- **Step 8's result and its one repeat (user's decision, 2026-12-25, before the repeat).** Selective FF passed. Selective N4 failed ST1 only, -0.025 [-0.062, 0.013] on 3,300-3,499; at n = 200 a drift-free market with this spread noise passes with probability 0.51. Step 8 is therefore repeated **once, for N4 only**, both arms, on seeds **4,100-5,099** (n = 1,000), with no interim look and no extension.
  - Conditions 1 to 4 and integrity are exactly as before: unadjusted ST1, 95% percentile bootstrap, band [-0.05, 0.05]. Any failed condition counts. An estimate adjusted for the regime path is reported, never gated. The rules for diverged runs and integrity failures apply; a crash reruns the same seeds whole.
  - The new block alone decides. The 200-seed failure is shown beside it wherever the result is used, and a pooled figure is descriptive only. Two looks raise the chance of a false pass at the edge of the band from 2.5% to at most about 5%.
  - **A second failure drops cell D for good.** Cell B stays. Then nothing is said about "both markets" for the learned field, step 7 selective is not run, n is the largest n_power of A, B and C, and the interval and trigger levels are not relaxed.
  - FF is not repeated, because it passed the registered rule. The report says that only the failed arm was repeated.
- **Step 1's result and the user's decision (2026-12-24).** w* = 20 on the extended grid, with best response 48, so ADR-009 s4's stop fired. The user accepted w* = 20. The field is not retuned.
- **Step 1c:** a lone fixed-spread maker at 17, 18, 19 and 64 against three at 20, run once. The focal baseline is the largest mean E over the 14 widths already run and these 4, ties to the smaller. The winner is accepted even if it is 48 or 64, and is described as close to not quoting. No further extension (lifted by the user on 2026-12-24, before any 4c result was read: 7, 9, 11, 13, 14 and 15 are run as well, so that every Phase 6 baseline uses one 24-width grid; `.10x/sanity/phase-6-headline-plan.md`). On these seeds this can only strengthen the adaptive maker's rival. The added widths were chosen after the matrix was seen.
- **Rule of step 7 (amended 2026-12-24, before any run):** in both regimes the grid is every integer from 1 to 20, then 24, 32, 48 and 64 (widened from 18 widths on 2026-12-24 with the user's approval, before any run). The baseline is the width with the largest mean E against the frozen field, ties to the smaller. An edge winner is accepted and described the same way. This replaces the extension and the stop. Only 48 and 64 are described as close to not quoting; a winner of 1 is flagged as an edge winner.
- **Step 1b also reports,** without gating, C (the summed `edge_fund` of the three informed seats, mean over seeds) as a paired ratio to T, and E by informed seat. The claim that informed trading is costlier in the selective regime rests on round 2's paired arms, both with makers at 16.
- **If the refitted field fails step 1b, the second regime is dropped** (two cells). No further candidate.
- **Phase 6 report, selective regime:** a sensitivity row with the fixed focal maker at 16, and each agent's own mean E with its interval, because beating a maker that hardly trades is a weak claim by itself. The frequent regime's write-up says that its lag-20 informed trader loses money on average.
- **The focal seat is seat 4, fixed now,** before any 4c mix is read, both in step 7 and in Phase 6's learned-field swap. Draws are keyed by seat, so the other three dealers' strategies stay paired when seat 4 changes.
- **Deviation from ADR-011 s2:** the estimator choice there is scoped to F, so a new population would choose again. pnl_fund is carried over instead. Both estimators define the same expected game, so only efficiency is at stake, and in F the margin was about 7%.
- **Also carried over unchanged:** eta = 0, the sigma half-life of 1e6, h, the order-flow window, the memory of a, the inventory limit and the strategy grid.
- **N = 2 and N = 1 are not repeated.** The equilibrium checks on the light N = 4 run are reported, not gated. Their seeds, missing from the table until 2026-12-24 and fixed before any selective learning output was opened: 3,700-3,899, with 4c's statistics, levels and delta (checks 3 and 3b, frozen and joint). "4c's statistics" includes the concentrated-play rule, with its bound from the selective run's own S, and the reading without the rule is shown beside it. The levels are 4c's per-item levels, labelled "not in a gated family". delta = 5,000 was argued from the frequent market and is kept for comparability only, so the measured bounds, each D and the ratio of the bound to each seat's mean payoff are reported beside it.
- The two regimes' mixes come from the same episode seeds, so they share market paths and are not independent replications.
- **Cost:** the learning is about 62% of 4c's queue, so about 14 to 15 hours on the second laptop, going by 4c's actual times for the same two populations (3.6 and 10.7 hours).

## Decision 3: the sensitivity grid is separate

Spec 7 (Phase 6) also asks for volatility multiplier by informed activity. That grid shows how the **frozen** 4c mixes behave away from where they learned. It needs no learning run and is labelled out-of-regime. Its activity axis is the entry threshold, which passes through the light regime (12 ticks). With a half-life of 1e6 the dealer's skew does not respond to volatility, so the volatility axis tests a dealer whose volatility estimate is wrong by design. The report says that too.

**Scope, fixed on 2026-12-24 before any run:** the fixed field only, with 4c's FF learner as its most-played strategy (99.8% of its mix). The learned field would mostly test four misfitted dealers at once. Plan: `.10x/sanity/phase-6-grid-plan.md`. It runs after the headline test has been read.

## Decision 4: how a fixed-spread maker is seated against frozen dealers (2026-12-24)

Step 7 and Phase 6's learned-field swap need one seat of a frozen population replaced by a fixed-spread maker.

- **`--mode evaluate ... --swap <seat>:<half_spread>`.** `--config`, the mixes file, its hashes and the seed guard are checked exactly as without the flag. The profile is drawn for every learning seat as before. Then the named seat becomes a `fixed_spread_maker` with that half-spread and the quote size of the dealer it replaces, and the run goes ahead.
- **Pairing holds by construction:** draws are keyed by seat, so the other dealers play the same strategies with and without the swap on the same seed.
- The seat must be one of the learning seats. The root `run_meta.json` gets a `swap` object only when the flag is used, so existing output does not change by a byte.
- **No change to the core or to any public header.** The swap lives in the runner.
- **Seeds:** the manifest gains shadow 2,600-2,699, pilot 2,800-2,899 and evaluate 2,900-3,499, on this branch only until 4c's attempt is done. Which block belongs to which step and regime is checked by the analysis tools.
- *Alternative rejected:* generating one config per drawn profile in Python. It would repeat the drawing rule outside the core and lose the provenance checks.

## Work this needs

Nothing in `python/` or `configs/seeds.json` on 4c's branch changes before 4c's attempt is done. After that:
- done on this branch: the selection tool, and `phase4a_tune`, `phase4b_measure` and `phase6_light` for steps 1 to 2;
- `phase4b_distinct`'s 4c analysis requires 1,400-1,499, and the stability module is tied to 4c's seeds;
- seed-manifest intervals for the new distinctness, stability, pilot and evaluate blocks;
- `pilot_select` needs exactly four pilots on 1,500-1,599 and chooses the estimator again;
- done on this branch as well: the tools of steps 3 to 5, step 7 (`phase6_baseline`) and step 8 (`phase6_light --population`).

## Alternatives considered

- **Two cells, no light regime.** Cheapest. It drops part of "done means, 1", so it is the user's call.
- **Three cells: light regime in the fixed field only.** Saves the N = 4 learning run, most of the time. It leaves open whether the learned-field result depends on the regime.
- **F's mixes in the light regime.** No learning cost, but the adaptive maker is tested where it never learned while its rival is retuned, so a loss would mean little.
- **A lower cap.** Rejected by C10. **Two informed seats:** untested; rejected because it also lowers the total cap and changes the mix of information.

## Open

- Nothing for the user.
