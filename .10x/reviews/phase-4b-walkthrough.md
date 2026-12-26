GATE FAIL on A-NULL (INV-SKEW and INV-BASE pass; every integrity item passes; not void).

# Phase 4b walkthrough: the competitive dealer

A check from ADR-010's gated family fails. The family is INV-SKEW, INV-BASE and A-NULL (m = 3, each one-sided at 0.05 / 3). **A-NULL fails:** with the informed traders switched off, the dealer's adverse-selection statistic a is 2.240 ticks (one-sided upper bound 2.273), against a bound of 0.25. ADR-007 expected a near 0 when uninformed; it is not, so the floor w = max(f·a, 0.5) is mostly non-informational. The two other items pass: the skew reduces inventory (INV-SKEW) and the dealer holds less inventory than the tuned fixed-spread maker (INV-BASE), and INV-BASE reads cleanly, with no confound. Nothing here says every check passes.

Branch `phase-4b`, on top of `master` at faba345 (see `git log` for the commits; the exit documents are committed at 2355606). Advisor reviews: `.10x/reviews/phase-4b-advisor-reviews.md` reviews 1-9, all Opus 5.5 (ADR-010 three times, the thresholds three times, the gate analysis twice, the attempt once). Review 9 cleared the too-good trigger. The final-reviewer pass is done (2026-12-02): no blocking findings, 7 non-blocking items fixed in the commit after 2355606; it recorded gcc 504/504 and pytest 764. The user's merge approval is pending.

Predicted, observed and post hoc are kept apart below:
- Predicted (232370e, before REPRO and the attempt): INV-SKEW PASS, INV-BASE PASS, A-NULL a low-confidence lean to FAIL (about 60%, expected size 0.1-1 tick).
- Observed: the gate result in section 3.
- Post hoc, reported only: section 4 and the false premise behind the predictions.

## 1. What was built

| Part | Where | What it does | Commit |
|---|---|---|---|
| ADR-010 | `.10x/adrs/ADR-010-competitive-dealer-phase-4b.md` | Observability, composition, rival levels, parameters by rule, seat swap, gate and readings, seeds. Three advisor reviews; also the ADR-006 note (second reserved block 51,000-59,999) and the ADR-007 amendments. | 7c041b2 |
| Pre-arrival series | core (engine, `BookView`, `StepSnapshot`), runner | `pre_arrival_ref[t]`: the reference price after the makers act and before any arrival, public, no RNG draw. New last column of `market.csv`. | b3505ac |
| Estimators | `core/include/equilibrium/dealer/` | Order-flow imbalance, volatility EWMA, adverse-selection (markout) estimator, volume-weighted, bounded memory. | ea1c225 |
| QuoteBuilder | `dealer/` | Pure quote: reservation price r = m - kappa q, placement shifted by the reservation offset, floor w = max(f a, 0.5), post-only, inventory limit, strict ADR-001 rounding; a never-crosses property test. | c2e241d |
| Dealer | `agents/competitive_dealer.hpp`, config, io | `QuotePolicy`, `CompetitiveDealer` with diagnostics, `CompetitiveDealerConfig` and JSON. Existing config hashes unchanged. | ef07af7 |
| Diagnostics export and measure tool | runner, `apps/dealer_tools` | `dealers` object in `run_meta.json`; `dealer_tools measure` (OLS, sigma, a sufficient statistics; DL-ANULL-TIE at 1e-9). | 4416907 |
| Shadow tool | `dealer_tools shadow` | A decorated focal seat evaluates 24 candidate strategies at the real act; byte-identical to a plain B10 run. | 04f37a0 |
| Seeds, configs, analysis | `python/` | Shared `seeds.py` guard; configs B10, B12, B10-off; measurement, power and distinctness modules. | 4e55268 |
| Parameters and configs | `configs/phase4b/` | Measured parameters; D, D0, D-off; f_high = 2; n = 200. | 2f36d34 |
| Gate analysis | `phase4b_gate.py` | Gate, replicate, plumbing and run modes; seed and hash guards; the gated family; reported rows. Reviews 7 and 8 applied. | da77e26, 4ccbfd4, 183fd6f |
| Post-hoc | `phase4b_posthoc.py` | Account decomposition, public-data replay of the shift, B10-off A-NULL mean (section 4). | 7adc1e8 |
| Guard extension | core dependency guard | The information-boundary include rule now applies to `dealer/` (advisor review 9 item 3). | 603624a |

Verification recorded at the time: REPRO against faba345 on phase3_f, T, TC_10, seeds 1-10, byte-identical at b3505ac and again at da77e26 (cc06ab0); pytest 736 passed after review 8 and 764 after the post-hoc module; CI passed on every commit pushed during tasks 1-5, and CI run 46823434274 is green on 2355606 (the exit documents). The final review recorded gcc 504/504. Check CI on the phase-4b HEAD (see git log) after the final-review fixes, before merge.

## 2. How the gate was set up

1. **Measurement, then distinctness, then power, before any dealer ran in the market.** Seeds 1,000-1,199 on the dealer-free arms B10 and B10-off gave beta_ticks 6.514402596117337, gamma 0.009962831558985233, sigma_prior_ticks 3.1681709401025966 and a_prior_ticks 3.659115666175702; no PnL file was read and the A-NULL mean was not computed (only its sd, 0.140574). Seeds 1,200-1,299 gave f_high = 2 by a rule fixed beforehand, so the A-NULL bound is 0.5 / 2 = 0.25 ticks (a mechanical a below that cannot move any quote of any grid strategy). Power: n = max(200, 6) = 200.
2. **The frozen file.** `.10x/sanity/phase-4b-thresholds.md` was committed alone (0c1ab93) after advisor reviews 4-6, and is never edited after a reserved run. It pins the configs by canonical hash; fixes the seed blocks (attempt 51,000-51,199, void rerun 51,200-51,399, LOOK replication 1,300-1,399); the gated family; the void, defect and replication rules; and "no attempt 2".
3. **Predictions** (232370e) were written after the thresholds and before REPRO or any run on 51,000.
4. **REPRO** passed against faba345 at da77e26 (cc06ab0) before the attempt, as the thresholds file requires (4a had run it late).
5. **The gate analysis was reviewed twice before the attempt.** Review 7 (2 blocking, 13 non-blocking): a missing seed now voids instead of refusing, and the analysis pins the config bytes by SHA-256. Review 8 (3 blocking, 2 hardening): a halted dealer seat, a failed measure call and an empty arm now void instead of refusing. The attempt ran once at 183fd6f with the REAL settings.
6. **Two deviations accepted before the attempt** (decisions.md 2026-12-02): A-BIAS reports the dealer's raw mean after burn-in, because the final EWMA is not exported and exporting it would change simulation output after REPRO; replicate mode skips the cross-arm config checks because only flagged arms run.

## 3. The result (attempt 1, seeds 51,000-51,199, n = 200)

**Gate: FAIL, on A-NULL. Not void.**

| Item | Estimate | Bound or CI | Threshold | Result |
|---|---|---|---|---|
| Integrity (CONS, MK4, CAP, INF-PX, PAR, BOOK, ACCT, DL-POST, DL-FLOOR, DL-EST, DL-ANULL-TIE, DL-INERT, B12 items) | 0 violations | - | 0 | PASS in every arm |
| LOOK (k = 4, 98.75%) | D 399.5, D0 781.7, B10 -571.0, D-off 115.1 | every CI contains 0 | CI contains 0 | PASS, no flag |
| INV-SKEW, D minus D0 | -198,208 shares^2 | upper bound -173,890 | below 0 | PASS |
| INV-BASE, D minus B10 | -271,428 shares^2 | upper bound -215,600 | below 0 | PASS |
| **A-NULL, D-off** | **2.24023 ticks** | **upper bound 2.27251** | **at most 0.25** | **FAIL** |

- INV-BASE reading: D's volume share 0.8677 [0.8632, 0.8721] is above B10's 0.7826 [0.7800, 0.7852]; D's limit_binding_share is 0.0000; B10's share of steps with |q| > 990 is 0.0717. Neither confound applies, so the pass reads as consistent with Ho-Stoll. (The runner's whole-run column gives -180,480 for INV-SKEW and -246,091 for INV-BASE, not gated.)
- A-NULL supporting figures: achieved half-width 0.03229 (expected about 0.021; below 0.125, so adequately powered); 0 seeds excluded; raw sign positive in 100% of seeds; floor_binding_share 0.4666 in D-off and 0.3027 in D; f_high = 2. D's own raw statistic is 3.478 [3.427, 3.531], and the D-off over D ratio is 0.644. Per the reading rule, a failure is reported with the floor-binding share and f_high; no parameter, grid value or threshold was changed.
- POP-D passes in D and D0 (ANCHOR 0.000332 [-0.0336, 0.0346] and 0.000841; CAPSHARE 0; ST3 0.99963 and 0.999614).
- **Reported, not gated.** Focal E: D 102,196 [100,342, 104,046], D0 112,967, B10 30,856, D-off 38,242, B12 29,762. **D minus B10 is +71,340 in E [67,137, 75,549] and +78,212 in pnl_fund [54,208, 104,786]; D minus B12 is +72,433 in E [68,227, 76,573].** D's m_0 against V is 2.50 per share [2.46, 2.54]; its V-based adverse part is -1.89 per share; A-BIAS is +1.593 (D's raw a, pooled after burn-in, is 3.486).
- **Too-good trigger (a) fired** (above +28,038); trigger (b) did not. Advisor review 9: **CLEARED.** By code inspection there is no path from V or from the current step's arrivals into the dealer; ACCT ties out; inventory_fund is 425.8 [-316.5, 1,166.1], about 0. The decomposition's c_t is partly set by D, so the DECOMP rows carry that caveat.
- **Welch row.** B10 against TC(10) of 4a (the same config, same config_hash 244d9613af5306e2): E +4,464 [73, 8,855]; pnl_fund -88 [-38,164, 37,988]. Two 95% tests, so one exclusion in about 10% of clean runs: read as a single chance exclusion (review 9). No attempt 2; 51,200-51,399 is released.

## 4. Post hoc (report only; expectations committed first in 11919ba, results in 7adc1e8)

**False premise.** The predictions assumed "D behaves like a 16-wide seat at the touch with the fixed makers". The touch is often thin (small_rival_share 0.742; small_rival_share counts steps where either side's best rival level holds under 10 shares; that is weaker evidence than "the touch is set by noise orders", because it does not show who owns the level; the mean spread in 4a's T was about 11 ticks), so "join" puts D about 5.5 ticks from the mid, inside B10's 10. That explains D's higher volume share and the sign of D minus B10.

**(A) Where the +71k comes from.** Most expectations were wrong. Paired D minus B10 in E: focal +71.3k; informed lag20 -46.2k [-48.1k, -44.4k]; lag5 -32.3k [-34.5k, -30.2k]; lag0 -7.3k [-9.2k, -5.4k]; noise +6.7k [4.96k, 8.44k]; institutional -1.1k; each 16-wide maker +2.6k to +3.2k; the sum is 6e-11. I had expected noise to be the main source, the informed seats to change little and the makers to earn less; all three were wrong. The focal gain is a volume part +32.4k [28.6k, 36.4k] plus a per-share part +38.9k [30.8k, 46.9k] (shares per seed 40,838 against 19,911; E per share 2.50 against 1.55; the CIs overlap). By counterparty, D earns +7.97 per share on lag20 (B10 +12.32) and trades about 3 times more with it; lag0 and lag5 are D's most adverse counterparties (-9.70 and -5.48 per share), as expected. Reading: lag20 trades on a V from 20 steps ago, which the flow of lag0 and lag5 has already moved through; the OFI shift leans D's quote with that flow, so D takes the other side of stale informed orders. Consistent with a public-information mechanism, not a leak, and not shown to be the cause.

**(B) Replay of the shift from public data: PASS** (on per-seed summaries: steps_acted, sigma_mean, kappa and |shift| q05/q50/q95; not each step's shift). 200 of 200 reserved D seeds (max relative error 8.5e-15) and 10 of 10 plumbing seeds 1,900-1,909 (3.7e-15), against a tolerance of 1e-9. OFI from `trades.csv`, sigma from `pre_arrival_ref`, q from `agents.csv`.

**(C) B10-off A-NULL mean: +1.434 [1.415, 1.453] ticks** (sd 0.141), as expected positive and in 1-2, below D-off's 2.240. About 64% of D-off's mechanical a is already in a dealer-free field. The remaining 0.81 ticks are the difference between D-off (seeds 51,000-51,199) and B10-off (seeds 1,000-1,199): an unpaired difference across seed blocks with no interval, so indicative only; reading it as the dealer's own presence or feedback is an interpretation.

## 5. What was surprising

1. **a is not near 0 with no information** (2.24 ticks in D-off; 1.434 in the dealer-free field). ADR-007 named the mechanical inflation as a risk and made A-NULL its check; the check failed by about a factor of nine against the bound. The direction of the A-NULL prediction was right, its size was not.
2. **D beats B10 by +71k in E,** where I predicted a negative difference, and the gain is taken from the lagged informed seats, not from noise. Trigger (a) fired for it.
3. **INV-BASE reads cleanly.** I predicted "confounded by lower volume"; D's volume share is higher (0.868 against 0.783).
4. **A-BIAS went the opposite way to carry-forward (iv).** The observable markout was expected to understate the V-based adverse part; D's raw a overstates it (+1.593).
5. **The skew costs D about 10.8k in E** (D0 earns 112,967 against D's 102,196 at the same volume share), for the INV-SKEW reduction.
6. **The predictions' premise was false** (above).

## 6. Seeds and the forking paths

| # | Look | Seeds | Outcome | Decision after it |
|---|---|---|---|---|
| 1 | Plumbing checks, disclosed | 1,900 | A 300-step run with fake parameters through the whole chain (f_high came out 2, placement not distinct at f = 8); a 2,000-step run with placeholder parameters that informed the f_high clarification; one summary-log run per config to read config_hash | Nothing set from them; the clarification of the f_high rule is disclosed in ADR-010 s4 |
| 2 | REPRO | 1-10 | Byte-identical against faba345 (b3505ac; cc06ab0 at da77e26) | None |
| 3 | Measurement and power | 1,000-1,199 | Parameters; sd 0.140574 | Parameters frozen; n = 200 |
| 4 | Shadow distinctness | 1,200-1,299 | f_high = 2 | A-NULL bound 0.25; grid fixed |
| 5 | Attempt 1, once | 51,000-51,199 | GATE FAIL on A-NULL | No attempt 2; 51,200-51,399 released |
| 6 | Post-hoc A and B | 51,000-51,199 (re-read), 1,900-1,909 (new runs) | Section 4 | None; reported only |
| 7 | Post-hoc C | 1,000-1,199 (re-read) | B10-off A-NULL mean +1.434 | None; reported only |

Unused: 1,300-1,399 (LOOK not flagged), 51,200-51,399 (released), 50,500-50,999 (never run on). What was decided after seeing data: the post-hoc work (asked for by review 9) and the 4c items in section 7. What was not changed after seeing data: the measured parameters, f_high, n, every threshold and statistic, the grid.

## 7. Limitations, open questions, and what it means for 4c

- **The floor is mostly non-informational,** so the 4c floor dimension (f in {1, 2}) scales a quantity that is largely not adverse selection. Whether to keep, re-derive or change the floor design is for the 4c header review; **the user decides any change to the floor design.**
- **The 4b dealer is not a learner.** D is a fixed rule at join, s = 1, f = 1. The +71k is a reported difference against a fixed-spread baseline in a field that is itself not an equilibrium (a width-10 maker beats the three at 16 by about 28k in edge). It is not a statement about adaptivity. Whether D belongs among 4c's comparisons is an open question for the header review.
- **4c inherits:** D's measured parameters, f_high = 2, the grid placement {improve, join, behind} x s {1, 4} x f {1, 2}, the B10 baseline with B12 as a sensitivity row, and the carry-forward items (ii) (re-tune on u at eta(lambda), recomputed from 701-900) and (vi) (the extended grid above 20, pre-registered). The handoff has the full list and the rerun commands.
- **Limitations that stand:** the DECOMP c_t is partly set by D; D's a is a market-wide average, not conditioned on depth; the post-hoc mechanism in section 4 is consistent with the data and not shown to be the cause; the remaining 0.81 ticks of a (D-off against B10-off) are an unpaired difference across seed blocks with no interval, indicative only, and the dealer's presence or feedback as its explanation is not isolated; the field and F's limitations from Phases 3 and 4a stand.
- **Not done:** the user's merge approval. The final review is done and CI is green on 2355606; re-check CI on the phase-4b HEAD (see git log) after the final-review fixes.

## 8. Interview questions

1. **"Your gate failed. Why is this a Phase 4b you can defend?"** A-NULL failed (2.240 against 0.25) and I report it as found. INV-SKEW and INV-BASE pass, integrity passes, LOOK is clean. The bound 0.5 / f_max, the gated family, the seeds and the thresholds were fixed before any reserved run; the frozen file was committed alone; REPRO ran before the attempt; the analysis was reviewed twice before it. I changed nothing after seeing the block and took no attempt 2.
2. **"The dealer beat the tuned baseline by 71k. Why isn't that a win?"** The gate does not test it, the dealer does not learn, and B10 is itself the best response to a field that is not an equilibrium (+28,038 over T in 4a). The trigger fired and was cleared by advisor review 9 on code inspection, ACCT, LOOK and inventory_fund; the public-data replay (200 of 200 seeds) ran afterwards, as supporting evidence. The gain comes from the lagged informed seats and, as a reading, a thin touch (small_rival_share is weaker evidence than "set by noise orders"). The post-hoc reading is descriptive, not a tested cause.
3. **"Why were your predictions wrong?"** They assumed D sat at the touch with the three makers at 16. The touch is often thin (small_rival_share 0.742 counts steps where either side's best rival level is under 10 shares, weaker evidence than "set by noise orders"), so D joins about 5.5 ticks from the mid, inside B10. That made the volume share higher, the sign of D minus B10 positive and INV-BASE clean. I got the direction of A-NULL right at about 60% and its size wrong.
4. **"What does A-NULL failing mean for the floor?"** a is 2.24 ticks even with no information, 1.434 in a field with no dealer. The floor w = f a binds in 30% of D's acts and 47% of D-off's, so most of what it reads is not adverse selection. ADR-007's premise was false here. What changes in 4c is the user's decision, at the header review.
5. **"Does the replay prove there is no leak?"** It compared per-seed summaries (steps_acted, sigma_mean, and the kappa and |shift| q05/q50/q95) recomputed from the public tape, the pre-arrival series and D's own inventory against the dealers export, to within 8.5e-15; it did not compare each step's shift. Advisor review 9 cleared the trigger earlier, on code inspection (no path from V or from current arrivals), ACCT, LOOK and inventory_fund of about 0; the replay ran afterwards and is supporting evidence, not the clearance. LOOK has a 5% false-alarm rate by design.

## Note, 2026-12-24 (after the gate): the focal baseline of 10

B10 was the best fixed width on 4a's coarse grid, which skipped 7, 9, 11 and 13 to 15. On the full grid, same tuning seeds, 14 earns 28,980 and 10 earns 26,516. So "the best fixed-spread maker" above means "the best on the coarse grid". The D minus B10 results are unchanged and are not recomputed against 14; Phase 6 compares against 14 (`.10x/sanity/phase-6-light-tuning.md`).
