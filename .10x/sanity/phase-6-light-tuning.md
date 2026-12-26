# Phase 6, light regime: refit of the makers (ADR-012 Decision 2, steps 1, 1b and 2)

## Before the runs (2026-12-24)

- **Rules:** unchanged. Step 1 is ADR-009 s4 (same grid, estimator E, edge rule), step 1b is ADR-012 Decision 1's conditions 1 to 4, step 2 is ADR-010 s4. Each runs once.
- **Runner:** `C:/eqb/l4c`, built from 8a7e053, the build of the 4c learning runs. No core, io or apps change since.
- **Seeds:** step 1 on 2,200-2,399, step 1b on 3,300-3,499, step 2 on 2,400-2,599.
- **Known when the predictions were written:** the heavy tuning result (w* = 16, best response 10, g(16) = 27,914) and the light selection table. No maker number from the light regime has been read, and no payoff, mix or regret from 4c.

**Predictions, step 1**
- w* is 12 or 16 (about 65%); narrower than 12 about 20%; 20 or wider, so that the edge rule fires, about 15%. Fewer informed trades mean less adverse selection, which favours narrower quotes, but the price is also 1.3 times further from V, which works the other way.
- The best response to w* is narrower than w* (about 80%), as in the heavy regime.
- No width is an equilibrium: g(w*) > 0 with every width rejected (about 85%).

**Prediction, step 1b:** passes conditions 1 to 4 (about 80%). If w* = 16, the config is L5's own and this is a repeat on new seeds.

## Step 1 result (2026-12-24, 15:52): the edge rule's stop condition fires

Base grid 24,200 runs, N = 1 profile 2,200, extension (whole 14 x 14 matrix, same seeds, once) 39,200. No refused or failed run. Raw output: `data/sim_results/phase4a_tune_light/` (gitignored).

- **Base grid:** w* = 20, best response 16, so the rule asks for the extension.
- **Extended grid:** w* = 20, g(20) = 5,984, best response **48**. No width is an equilibrium. ADR-009 s4: "If w* or a best response to w* is then 48, Phase 4a stops and the result goes to the user."
- Best response 48 to the field at 20: mean E 2,195 on about 76 shares a run. That is close to not quoting. At w' = 16 mean E is 41; at 20 it is -3,788 [-5,126, -2,535].
- **Steps 1b and 2 are not run.**

| Config, 200 seeds | Heavy | Light |
|---|---|---|
| (16, 16): mean E of the first maker | -1,398 | -16,969 |
| (10, 16): mean E of the first maker | 26,516 | -31,201 |
| (16, 16): shares traded by the three informed traders | 66,017 | 34,980 |
| (16, 16): their summed mean E | 449,061 | 563,326 |
| (16, 16): their E per share, ticks | 6.8 | 16.1 |

Heavy numbers are 4a's tuning runs on seeds 701-900.

**Reading (corrected after advisor review, 2026-12-24).** The light regime trades less but informed trading costs the others more. Checked on the selection runs, 200 seeds per arm, paired, four makers at 16 (`edge_fund`, whole run):

| Arm | lag 0 | lag 5 | lag 20 | Sum C | C over T's [95% CI] |
|---|---|---|---|---|---|
| T, round 1 | 337,801 | 196,848 | -74,533 | 460,115 | 1 |
| L1, entry 6 | 349,689 | 201,624 | -34,735 | 516,578 | 1.12 [1.12, 1.13] |
| L2, entry 9 | 356,137 | 205,244 | -9,722 | 551,658 | 1.20 [1.19, 1.21] |
| L3, participation 0.25 | 339,280 | 200,047 | -45,581 | 493,745 | 1.07 [1.07, 1.08] |
| L4, order size 5 | 273,503 | 201,799 | 31,737 | 507,038 | 1.10 [1.09, 1.11] |
| T, round 2 | 330,867 | 193,217 | -72,491 | 451,593 | 1 |
| **L5, entry 12** | 352,275 | 204,003 | 8,847 | 565,125 | **1.25 [1.24, 1.26]** |

- **72% of L5's rise is the lag-20 trader no longer losing money.** In T it trades on an old V after the fresher traders have moved the price. A 12-tick threshold filters those trades out. The two fresher traders earn 6% more, on far fewer shares.
- Of the 113,532 rise, the four makers together bear 58,359, the institutional trader 25,983 and noise 29,191.
- **Every candidate raises C.** None of the levers tried makes informed trading cheaper for the others.
- **The field is not broken.** g(20) = 5,984 against 27,914 in heavy, and when all four share a width, each earns 4,183 at 24, 14,586 at 32 and 27,401 at 48. What fails is narrower: against three makers at 20, no width up to 48 earns a lone fixed-spread maker more than 2,195. Widths 17 to 19 were not run.
- Decision 1 selected on informed **shares** and said that this was not a claim about cost ("each one may cost the maker more"). The cost was not measured before the choice.

**Predictions:** w* of 12 or 16 (65%), wrong. Best response narrower than w* (80%), wrong on the extended grid. No equilibrium width (85%), right.

## The user's decision and the next runs (2026-12-24, before they run)

- **User decision:** keep L5 as the second regime, renamed "selective" (the normal market is "frequent"); accept w* = 20 without retuning; step 1c; drop the regime if step 1b fails. ADR-012, the spec and ADR-006 are amended.
- **Step 1c:** `phase4a_tune run focal`, widths 17, 18, 19 and 64 against three at 20, seeds 2,200-2,399, once. Baseline: largest mean E over the 18 widths, ties to the smaller, an edge winner included.
- **Step 1b:** `configs/phase6/light_refit.json` (four makers at 20) against T, seeds 3,300-3,499, conditions 1 to 4, plus C, reported only.
- **Predictions.** Step 1c: 48 stays the largest (55%), 17 or 18 wins (25%), 64 wins (20%). Step 1b: passes (75%). The risk is condition 3, because wider makers hold the price less tightly. C ratio above 1 (95%).

## Step 1c result (2026-12-24): the focal baseline is 19 ticks

800 runs, no refused or failed run. Column of three makers at 20, 200 seeds:

| w' | 16 | 17 | 18 | **19** | 20 | 24 | 32 | 48 | 64 |
|---|---|---|---|---|---|---|---|---|---|
| mean E | 41 | 2,353 | 4,757 | **5,291** | -3,788 | -1,228 | 804 | 2,195 | 3,181 |

- 19 earns 5,291 [3,165, 7,303]. 18 is a near-tie at 4,757 [2,647, 6,800]; the rule takes 19. Undercutting the field by one tick wins the trades that pay.
- **The stop was an artefact of the grid's gap between 16 and 20.** The baseline is a real market maker, not one that hardly quotes. It earns far less than the frequent regime's (26,516).
- With 19 in the grid, g(20) would be 9,079, not 5,984. The field stays at 20 by the user's decision. The best response is one tick inside it, as in a Bertrand game.
- **Prediction:** 48 to stay the largest (55%), wrong. 17 or 18 (25%), wrong by a tick.

## Step 1b result (2026-12-24): the refitted field passes

Four makers at 20 against T, seeds 3,300-3,499, 400 runs, every integrity item passes. Config hash 8c9169cf922b7f58.

| Condition | Value | Bound |
|---|---|---|
| 1. Informed shares, ratio to T | 0.525 [0.522, 0.528] | upper end at most 0.6 |
| 2. ANCHOR; CAPSHARE | -0.016 [-0.037, 0.006]; 0 for every seat | at most 0.15; below 0.5 |
| 3. mean abs(ref - V), log ratio to T | 0.287 [0.281, 0.292], a factor of 1.33 | upper end at most ln 2 |
| 4. ST1, ST2, ST3 | pass | |

- **C, reported only:** 536,719 against T's 445,246, ratio 1.21 [1.19, 1.22]. By lag 0, 5 and 20: 335,038, 188,391 and 13,290, against 329,317, 190,663 and -74,734. Here the whole rise is the lag-20 trader's; the two fresher traders earn the same as in T.
- **Prediction:** passes (75%) and C above 1 (95%), both right.

## Step 2, before the run (2026-12-24)

- Arm: focal seat at 19, three makers at 20, seeds 2,400-2,599. Runner and `dealer_tools` built from 89a316f (`C:/eqb/p5r`); on 4 plumbing seeds its output equals the 4c build's byte for byte apart from `git_commit`.
- **Predictions, against the frequent regime's values:** a_prior higher, by a factor of 1.2 to 2.5 (75%); sigma_prior within 20% (75%); beta within 30% (60%).

## Step 2 result (2026-12-24): the selective dealer's parameters

200 seeds, estimator flags all ok. Raw output: `data/sim_results/phase6_measure_light/`.

| Parameter | Selective | Frequent | Ratio |
|---|---|---|---|
| beta_ticks | 5.924345703373227 | 6.514402596117337 | 0.91 |
| sigma_prior_ticks | 3.6483129345941356 | 3.1681709401025966 | 1.15 |
| a_prior_ticks | 4.105729472731587 | 3.659115666175702 | 1.12 |
| gamma | 0.007513042302188813 | 0.009962831558985233 | 0.75 |

**Predictions:** sigma_prior and beta right; a_prior higher, but by 1.12, below the predicted 1.2 to 2.5.

**Next (steps 3 to 5):** the selective configs FF (one dealer at seat 4, three makers at 20) and N4 (four dealers), with these values and everything else as in 4c. They are committed before the distinctness run.

## Steps 3 to 5, before the runs (2026-12-24)

- **Step 3:** 4c used its fixed-spread population B10, not N4, so the selective run uses one maker at 19 against three at 20. Seeds 2,600-2,699, 10,000 acts per seed, the 4c rule.
- **Step 4:** FF and N4, 12 strategies, 100 seeds each (2,400 runs); 4c used 80 seeds only because 20 had already been used. The short learning runs stay on 1,950-1,999: the runner allows no learning on 2,700-2,799.
- **Step 5:** FF and N4 on 2,800-2,899, eta 0, S only. It runs only if steps 3 and 4 pass.
- **Predictions.** Step 3: every required pair distinct (90%). Step 4: passes (85%); the largest gap is larger than 4c's 269 ticks (60%). Step 5: no diverged run (95%); each S within a factor of 1.5 of its 4c value (70%).

## Steps 3 to 5, results (2026-12-24, runner built from 98862cf)

- **Step 3, distinctness: passes.** 100 seeds, 1,000,000 acts: every required pair is distinct, and there is no behavioural duplicate.
- **Step 4, stability: passes.** 0 failures in 2,400 runs and in both 50-episode learning runs. Largest gap from V 182 ticks (4c: 269; limit 1,000). With 100 seeds per strategy and population, a blow-up rate of up to about 3% in any one of them is not ruled out.
- **Step 5, pilot:** 100 seeds each, no halted or diverged run and no reproduce failure.

| Population | S, selective | S, frequent (4c) | Ratio | Learn file |
|---|---|---|---|---|
| FF | 155140.29799954285 | 282196.4119825292 | 0.55 | `configs/phase6/learn/FF.json`, L = 5 |
| N4 | 139565.55300068576 | 178777.82355361435 | 0.78 | `configs/phase6/learn/N4.json`, L = 6 |

- **Predictions:** distinctness, stability and no divergence right. The largest gap is smaller than 4c's, not larger: wrong. S within a factor of 1.5: right for N4, wrong for FF.
- **Next:** step 6, the two learning runs on the second laptop, only after 4c is finished.

## The 24-width grid, before the runs (2026-12-24; rule in `phase-6-headline-plan.md`)

- **Frequent:** 7, 9, 11, 13, 14, 15, 17, 18, 19, 24, 32, 48 and 64 against three at 16, seeds 701-900. First, one cell already run (10 against 16) is repeated with the new runner and must match 4a's `summary.csv` byte for byte.
- **Selective:** 7, 9, 11, 13, 14 and 15 against three at 20, seeds 2,200-2,399.
- **Predictions.** Frequent: the best width moves off 10 (75%), to 13, 14 or 15 (70%), at a mean E of 27,000 to 40,000. Nothing at 17 or wider wins. Selective: 19 stays the best (97%).

## The 24-width grid, results (2026-12-24)

The repeated cell (10 against 16) is byte-identical to 4a's. 3,800 runs, none refused or failed. Reports: `grid24_report` in `phase4a_tune` and `phase4a_tune_light`.

| Frequent, w' | 9 | 10 | 11 | 12 | 13 | **14** | 15 | 16 | 64 |
|---|---|---|---|---|---|---|---|---|---|
| mean E | 26,162 | 26,516 | 24,956 | 26,281 | 27,805 | **28,980** | 26,505 | -1,398 | 5,869 |

- **Frequent: the baseline is 14**, 28,980 [25,434, 32,364], against 26,516 for 10. The top is flat from 9 to 15, so the choice inside it is close to a tie. The coarse grid understated the rival by about 2,500 tick-shares, which is small next to 4b's lead of 71,340 over the 10-tick maker (other seeds, so not a recomputed difference).
- **Selective: 19 stays the baseline**, 5,291. None of the added widths earns more than 0.
- **Field:** with this column, g(16) is 30,378 instead of 27,914. The field stays at 16.
- **Predictions:** all right. The mean E is at the low end of the predicted 27,000 to 40,000.

## Step 6: selective learning, before the runs (2026-12-24)

- 4c's verdict (PASS) is read, so these predictions are informed by its mixes. ADR-012 fixed the runs before that: E = 40,000, episodes 60,000-99,999, L = 5 (FF) and 6 (N4), S from step 5, nothing changed since.
- **Build:** 19d4d6c, clean, gcc-release at `C:/eqb/l6`, runner SHA-256 70157e37...6d175, same file on both laptops. 50 plumbing episodes per population (seeds 1,950-1,999, learning seed 1,001) are identical on both except for the wall time.
- **Hashes:** config FF 2becbc93dc316df0, N4 36e1969b47c5e0d8; learn FF 240997886f7d0f1e, N4 d9f5bda8491e0d74.
- **4c's rules apply:** clip.json, exit codes and counts are read first; more than 0.1% clipped resets S once and restarts from episode 0; a crash reruns whole; a diverged run stops learning.
- **Predictions.** Both runs finish with nothing clipped or diverged (95%). Every learner ends on one strategy for more than 99% of its episodes (90%), with the last switch before episode 1,000 (85%). FF: join or behind with s = 1 (75%), f = 1 (80%). N4: at least three of four seats behind (75%), at least two on s = 4 (65%), at least three on f = 1 (70%). Whether seat 4 has the same strategy as in 4c: about 25%, no better than chance among the likely ones.

## Step 7, frequent regime: before the run (2026-12-25)

- **Order:** the plan lists step 7 after step 8. The frequent half uses only 4c's finished N = 4 mixes and nothing selective, so it is run now, while the selective N = 4 run is still learning. Step 8 cannot change it, and neither can its result change step 8. The selective half waits for step 8.
- **Run:** seat 4 replaced by a fixed-spread maker, 24 widths, seeds 3,100-3,299, build 19d4d6c (`C:/eqb/l6`), config 61ce61a2c648785c, learn 2b3422dffc116836, mixes 4c's `N4/final.json`. Rule as in ADR-012: largest mean E, ties to the smaller.
- **Premises.** The three dealers quote about 4 ticks each side of the price and follow it, so a narrow fixed maker competes with them for flow and is picked off by informed traders. A wide one trades only when the dealers' quotes are swept, mostly by the institutional trader.
- **Predictions.** The best width is 14 or more (75%), and 20 or more (50%). Every width from 1 to 4 loses money (85%). The best mean E is above 0 (90%) and below the 28,980 of the fixed field (85%).

## Step 7, frequent regime: result (2026-12-25)

4,800 runs, none refused or failed. mixes_hash 051e60ee13a24f8d (4c's N4). Report: `phase6_step7_heavy_report` in `data/sim_results`.

| w' | 1 | 4 | 10 | 14 | 16 | 19 | 20 | 24 | 32 | 48 | **64** |
|---|---|---|---|---|---|---|---|---|---|---|---|
| mean E | -193,828 | -69,571 | -12,382 | -4,349 | -1,999 | -209 | 292 | 1,277 | 2,124 | 3,260 | **4,246** |
| volume per run, shares | 66,407 | 17,402 | 2,396 | 877 | 593 | 372 | 326 | 215 | 139 | 99 | 86 |

- **The baseline for cell C is 64**, 4,246 [4,021, 4,485], ahead of 48 by 987 [805, 1,165]. It is the edge of the grid and is accepted without extension, as the rule says. It trades 86 shares in 15 fills per run, so it is **close to not quoting**: against three learned dealers, no fixed-spread maker that trades regularly makes money.
- Mean E rises with every step in width, so a wider maker might earn more. The grid is not extended.
- **What this means for cell C, said before its run:** in 4c's evaluation seat 4 of N = 4 lost 4,802 per run (other seeds). Against a rival earning about +4,200, the adaptive maker is expected to come out **behind** in this cell, by about 9,000. The seat, the mix and the rule were fixed before either number was known, and none of them changes.
- **Predictions:** all right.

## Step 6: selective learning, result (2026-12-25)

- **FF:** 12-24 19:57 to 12-25 00:08. **N4:** restarted whole after the crash, 12-25 02:36 to 17:00. Each exit 0, 40,000 of 40,000 episodes, 0 voided, 0 reproduce failures, 0 diverged, 0 integrity counts, **0 clipped evaluations**. SHA-256 of all four N4 files is equal on both laptops: `final.json` 185e289f...78b1, `episodes.jsonl` f68b1250...32dd. The mixes were opened only after both runs were done.

| Run | Seat | Strategy | Share of episodes | Last play of another | In 4c |
|---|---|---|---|---|---|
| FF | 4 | behind, s = 1, f = 1 | 99.95% | 41 | join, s = 1, f = 1 |
| N4 | 4 | behind, s = 4, f = 1 | 99.69% | 256 | behind, s = 1, f = 1 |
| N4 | 5 | behind, s = 1, f = 1 | 99.76% | 301 | behind, s = 4, f = 1 |
| N4 | 6 | behind, s = 4, f = 1 | 99.89% | 75 | behind, s = 4, f = 0 |
| N4 | 7 | behind, s = 1, f = 1 | 99.95% | 37 | behind, s = 4, f = 1 |

- Raw epsilon at most 3.2 (FF) and 4.4 (N4) tick-shares per episode. A training diagnostic on one learning seed, not evidence of an equilibrium.
- **Predictions:** all right. Seat 4 has another strategy than in 4c.

## Steps 8 and 7 (selective), before the runs (2026-12-25)

- Same build (19d4d6c). Step 8 on 3,300-3,499 for FF and N4, against 4c's mixes. Step 7 selective on 2,900-3,099, only if step 8 passes for N4.
- **Step 8 predictions.** FF passes all conditions (85%), with a ratio of informed shares between 0.45 and 0.60 (85%). N4 passes all (70%); the likeliest failures are condition 1, since dealers that quote behind may cut informed volume in both markets, and the spread's stationarity. No diverged run (97%).
- **Step 7 predictions.** The best width is 48 or 64 (80%). Every width from 1 to 4 loses money (85%). The best mean E is between 0 and 10,000 (85%).

## Step 8: result (2026-12-25). FF passes, N4 fails condition 4

Seeds 3,300-3,499, build 19d4d6c. Integrity passes in all four arms, no diverged run. mixes_hash: selective FF 14919bab7c9c3aeb, N4 c34a1b73bd11774f; 4c's as before.

| Selective arm | 1 informed shares, ratio | 2 ANCHOR | 3 ln distance from V | 4 ST1 (spread) | ST2 | ST3 | Verdict |
|---|---|---|---|---|---|---|---|
| FF | 0.465 [0.462, 0.469] | -0.017 [-0.039, 0.004] | 0.375 [0.369, 0.381] | -0.016 [-0.039, 0.008] | pass | pass | passes |
| N4 | 0.379 [0.375, 0.382] | -0.019 [-0.042, 0.005] | 0.421 [0.416, 0.427] | **-0.025 [-0.062, 0.013]** | pass | pass | **fails** |

- **The failure:** ST1 needs the whole interval inside [-0.05, 0.05]. The estimate is inside and the interval contains 0, but its lower end is -0.062. By ADR-012 this goes to the user. Step 7 in the selective regime is held.
- **Diagnosis, after the result, on the same runs** (no new seeds, no payoff read). The share of stressed steps is 1.2 points lower in the late window than in the early one on these seeds, the same in every arm because V's regime path is exogenous. The per-seed change in log spread correlates 0.87 with the per-seed change in that share. With that change regressed out the estimate is 0.005 +-0.018. In quiet steps alone the spread is 2.90 early and 2.87 late. All four arms, 4c's included, have the same sign, and their per-seed values correlate at 0.90 or more.
- **Why this arm and not the others:** its stressed spread is 2.5 times its quiet one (7.3 against 2.9 ticks), so the same chance in the regime path moves it most: per-seed sd 0.268, against 0.131 to 0.170 in the other arms.
- **Predictions:** FF right. For N4 I gave 70% to a pass; the failure is one of the two I named.
- **Limits of the diagnosis (advisor's review, 2026-12-25).** The unadjusted test does not show stationarity, and the evidence for it is post hoc. The four arms share one set of regime paths, so their common sign is not corroboration. Quiet steps alone: log ratio -0.009 +-0.022. Stressed steps alone: 7.34 early, 7.31 late. 4a found informed inventory still growing through the run, so a small real drift is possible.
- **The check was underpowered for this arm, which should have been computed beforehand.** Resampling the per-seed values: with no drift at all this market passes at n = 200 with probability 0.51, at 400 with 0.92 and at 1,000 with 1.00. With a true drift of -0.025 it passes at 1,000 with probability 0.85, and with a drift of 0.05 with 0.025 at any n.

### The repeat (approved by the user on 2026-12-25; rule in ADR-012, step 8)

- Selective N4 against 4c's N4, once, on 1,000 fresh seeds, 4,100-5,099. Conditions 1 to 4 and integrity as before, unadjusted, same bands. No interim look and no extension.
- The new block alone decides. The 200-seed failure is shown beside it everywhere. Two looks raise the chance of a false pass at the edge of the band from 2.5% to at most about 5%.
- A second failure drops cell D for good. Cell B stays, since the selective FF passed its own check. Then nothing is said about both markets for the learned field, and step 7 selective is not run. The interval and trigger levels stay as they are.
- FF is not repeated: it passed the registered rule. The report says that only the failed arm was repeated.
- **Prediction:** passes all conditions (85%). ST1's interval is about +-0.017 wide around a value within 0.02 of 0 (80%). A failure would most likely be ST1 again.
- Until this is decided, step 7 selective and the selective equilibrium check wait, because both show payoffs in the market in question.

## Step 8, the repeat for N4: passes (2026-12-25)

Seeds 4,100-5,099, both arms, build 19d4d6c, tool at cf18ae6, run once. Integrity passes, no diverged run. Report: `phase6_step8_N4_repeat_report` in `data/sim_results`.

| Selective N4 | First check, 200 seeds | Repeat, 1,000 seeds (decides) | Limit |
|---|---|---|---|
| 1 informed shares, ratio | 0.379 [0.375, 0.382] | 0.379 [0.377, 0.380] | 0.6 |
| 2 ANCHOR | -0.019 [-0.042, 0.005] | 0.004 [-0.007, 0.014] | +0.15 |
| 3 ln distance from V | 0.421 [0.416, 0.427] | 0.421 [0.418, 0.424] | ln 2 |
| 4 ST1, spread | **-0.025 [-0.062, 0.013], fail** | **0.010 [-0.007, 0.027], pass** | +-0.05 |
| 4 ST2, depth | 0.003 [-0.006, 0.012] | -0.000 [-0.004, 0.004] | +-0.05 |
| 4 ST3 | pass | pass | |

- **Reported, not gated** (regression on the change in stressed share): d 0.0101, change in stressed share 0.0023, corr 0.881, adjusted 0.0043 +- 0.0080.
- **What it shows:** the mean spread changes by less than 5% between the two windows, conditional on one learning run. Not that the drift is zero. Only the failed arm was repeated.
- **Prediction:** right. **Cell D stays.** Steps 7 selective and the selective equilibrium check go ahead.

**Prediction for the selective equilibrium check (3,700-3,899, before the run):** both the frozen and the joint check support an approximate equilibrium at 5,000 (80%), at least one of them only through the concentrated-play rule (75%). LOOK contains 0 (95%).

## Step 7, selective regime: result (2026-12-25)

4,800 runs on 2,900-3,099, none refused or failed. mixes_hash c34a1b73bd11774f. Report: `phase6_step7_light_report` in `data/sim_results`.

| w' | 1 | 4 | 10 | 14 | 19 | 20 | 24 | 32 | 48 | **64** |
|---|---|---|---|---|---|---|---|---|---|---|
| mean E | -231,784 | -84,671 | -20,908 | -7,907 | -1,605 | -1,096 | 80 | 929 | 1,789 | **2,448** |
| volume per run, shares | 35,920 | 10,613 | 1,941 | 672 | 240 | 205 | 125 | 78 | 59 | 53 |

- **The baseline for cell D is 64**, 2,448 [2,271, 2,630], the edge of the grid, 659 [534, 789] ahead of 48. About 53 shares in 9 fills per run: **close to not quoting**, as in the frequent market.
- **Predictions:** all right.

## Selective equilibrium check: result (2026-12-25, reported, not gated)

Seeds 3,700-3,899, build 19d4d6c. All integrity items pass, no diverged run, LOOK contains 0. Output: `phase6_check_selective` and `phase6_check_selective_analysis`.

| Check | Reading | Largest bound on a gain | Without the concentrated-play rule |
|---|---|---|---|
| 3, frozen mixes | supports, discriminates | 20 | supports |
| 3b, joint play | supports, discriminates | 858 (seat 4) | **inconclusive** |

- delta = 5,000 is large here. The seats' mean payoffs are 1,096, -2,345, 971 and -2,485, and D is 6,218 to 6,463. For seat 4 the joint bound is 0.78 of its mean payoff, so the joint check says little at the scale of what seat 4 earns.
- Conditional on one learning run. Not a Nash equilibrium, and nothing about strategies outside the grid.
- **Before cell D's run:** seat 4 earns about 1,100 here and its rival about 2,400 (on other seeds), so the adaptive maker is expected to come out slightly behind. (Corrected the same day, after the power run: the sentence first said "no difference shown" was likeliest, on the assumption of a half-width near 2,000. Cell D's sd is 5,915, so its half-width is far smaller and a gap of about 1,300 will show.)
- **Predictions:** all right.
