# Selecting the informed-light market (ADR-012, Decision 1)

The rule is in ADR-012. This file holds what was expected before the run, and then the result.

## Before the run (2026-12-23)

- Runner build 8a7e053 (the build of 4c's learning runs). Arms T and L1 to L4, seeds 2,000-2,199, `python -m equilibrium_analysis.phase6_light run` then `analyze`. One run; it is repeated only after a crash, with the same seeds.
- Only a plumbing run on seeds 1,900-1,903 has been made. Its statistics were not read.
- Nothing else of these arms is known, except L3's and L4's trader parameters from Phase 3 with one maker (ADR-012, first section).

**Predictions, by the orchestrator, low confidence:**

| Candidate | 1 lighter (ratio at most 0.6) | 2 anchored | 3 level (at most 2x T) | 4 stationary |
|---|---|---|---|---|
| L1 | fails, ratio 0.65-0.85 | passes | passes | passes |
| L2 | close, ratio 0.45-0.7 | passes | passes | passes |
| L3 | fails, ratio 0.6-0.9 | passes | passes | passes |
| L4 | fails, ratio 0.6-0.9 | passes | passes | uncertain |

Most likely outcomes: L2 is selected (about half), or no candidate qualifies (about a third).

## Result (2026-12-23, 23:12): no candidate qualifies

One run, 1,000 simulations, every integrity item passes in all five arms. Raw output and the full report: `data/sim_results/phase6_light/` (gitignored), `selection.md` and `.json`.

| Arm | Informed shares, ratio to T | 1 | ANCHOR | mean abs(ref - V), ticks (T: 8.92) | 2, 3, 4 | Informed share of volume (T: 47.9%) |
|---|---|---|---|---|---|---|
| L1, entry 6 | 0.773 [0.770, 0.776] | **FAIL** | -0.016 [-0.048, 0.015] | 9.59 | pass | 41.2% |
| L2, entry 9 | 0.633 [0.629, 0.637] | **FAIL** | -0.015 [-0.043, 0.012] | 10.55 | pass | 36.3% |
| L3, participation 0.25 | 0.877 [0.875, 0.878] | **FAIL** | -0.019 [-0.053, 0.014] | 9.41 | pass | 44.4% |
| L4, order size 5 | 0.778 [0.775, 0.781] | **FAIL** | -0.021 [-0.059, 0.016] | 10.34 | pass | 41.5% |

- **All four fail only condition 1:** none cuts informed trading to 0.6 of T's. None comes near the bounds on anchoring or level (at most 1.19 times T's level, against a bound of 2).
- L2 misses by 0.033 and its interval excludes 0.6. More seeds would not change that.
- **Predictions:** all four ratios fell in the predicted ranges. "No candidate qualifies" had been given about a third. ST passed for L4, which had been called uncertain.
- **Status:** ADR-012 allows no new candidate and no change to the rule without the user's decision. Nothing further was run.

**Options for the user:**
1. **One more candidate, L5: entry 12 ticks,** same rule and bounds, on fresh seeds 3,500-3,699, run once. Extrapolating L1 and L2 suggests a ratio of about 0.55. The candidate is chosen after seeing this table, and the report must say so; no maker number was read. If it fails, the light regime is dropped or comes back to the user. Recommended.
2. Accept L2 by moving the bound to 0.65 after the result. Cheaper, but it changes a threshold to fit a known number.
3. Drop the light regime: two cells, and the spec's definition of done changes.

## Round 2, before the run (2026-12-24)

- **User decision (2026-12-24): option 1.** One more candidate, **L5: entry 12 ticks**, against T, seeds 3,500-3,699, same rule and bounds, same runner build, one run. L5 was chosen after seeing round 1's table, and Phase 6's write-up must say so. No maker number was read.
- If L5 fails, nothing further is tried without the user.
- **Prediction:** ratio 0.50-0.58, passes condition 1 (about 85%); level about 1.3 times T's, passes; anchoring and stationarity pass. Selected: about 80%.

## Round 2 result (2026-12-24, 14:32): L5 is selected

400 simulations, every integrity item passes in both arms. Raw output: `data/sim_results/phase6_light_round2/` (gitignored). Config hash edad66d907a0dba0.

| | L5 | Bound |
|---|---|---|
| 1. Informed shares, ratio to T | 0.535 [0.531, 0.539] | upper end at most 0.6 |
| 2. ANCHOR | 0.013 [-0.012, 0.038] | upper end at most 0.15 |
| 2. CAPSHARE | 0 for every seat | below 0.5 |
| 3. mean abs(ref - V), log ratio to T | 0.276 [0.271, 0.281], a factor of 1.32 (11.6 ticks against 8.8) | upper end at most ln 2 |
| 4. ST1, ST2, ST3 | pass | |

- Informed share of volume: 32.2%, against 47.6% in T. The slowest trader is cut most: seat 3 (lag 20) trades 41% of its shares in T, seat 1 (lag 0) 60%.
- **The price is looser as well as the trading lighter:** 1.32 times T's distance from V. Any comparison between the two regimes carries both changes.
- **Prediction:** right on every item.
- Round 1's four candidates failed; L5 was added after seeing them. Phase 6's write-up says so.

**A note on the report:** it prints informed shares and the informed share of volume, as the ADR asks. Together they give the market's total volume, which is close to what all four makers trade together. It is not a payoff and no condition uses it.
