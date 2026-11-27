GATE FAIL on TUNE-CONF (predicted before any reserved run) and WC-MARKOUT (opposite direction; possible per ADR-009 s6, not predicted).

# Phase 4a walkthrough: competing fixed-spread makers

A check from the spec's own sanity text fails. Spec section 7, Phase 4a: "the tightest maker gets the most fills and the worst post-trade markout (the winner's curse); results do not depend on seat index. Tuned field widths chosen here on training seeds." Read clause by clause: "the tightest maker gets the most fills" passes (WC-FILLS, all six comparisons); "and the worst post-trade markout" **fails** (WC-MARKOUT, all three comparisons, in the opposite direction: the tightest maker has the least adverse markout per share); "results do not depend on seat index" passes (SEAT). The tuned field exists (w* = 16) but is not an equilibrium, and the out-of-sample confirmation of it fails (TUNE-CONF), as the advisor predicted from the tuning data before any reserved run. Nothing here says every spec check passes.

Branch `phase-4a`, 18 commits on top of `master` at 3120adb, HEAD f9f9647 when this was written (22 at merge, HEAD 0b8bf78 plus the merge-approval docs commit: final-review fixes e62e15a, records d57c9c7, ASan test fix 0b8bf78). Advisor reviews: `.10x/reviews/phase-4a-advisor-reviews.md` reviews 1-6 (all on Opus 5.5: ADR pre-phase review, re-review, thresholds review and confirmation, tuning result, gate module, exit review). The exit review (review 6) is CHANGES REQUIRED: the gate reading is correct (FAIL, not void, no replication, no attempt 2); the WC-MARKOUT reversal is real; c_t, rotation pooling and per-share weighting are ruled out as artefacts; no leak and no accounting bug.

Predicted, declared and then observed are three different things, and the entries below keep them apart:

- TUNE-CONF: failure predicted by advisor review 4 from the in-sample tuning data, before exploration and before the reserved run; the user then chose to run the attempt with the failure declared. Declaring it does not convert it to a pass.
- WC-MARKOUT: ADR-009 s6 said it "may fail for a structural reason", and fixed the decomposition as the explanation to offer. It did not predict a failure, so this document does not call it predicted.
- ST1-T: failed in exploration (n = 100), was declared at risk, and passed in the attempt (n = 200).

## 0. User decisions (decisions.md, 2026-11-26)

1. Spec 4.11 `--seats` dropped; configs come from one tested Python generator. ADR-006 note approved: the field is tuned at eta = 0 (minimum-epsilon symmetric width, N = 4, population F); the focal baseline is re-tuned on u once 4c fixes lambda, from the 4a data; later exploration uses 1,000-49,999.
2. After advisor review 4: run exploration on 501-600, then attempt 1 on 50,300-50,499 as fixed in the thresholds, with the TUNE-CONF failure declared in advance (commit 57d1258).
3. After the ST1-T failure in exploration: run attempt 1 now, with ST1-T declared at risk next to the predicted TUNE-CONF failure; nothing changed (commit b3a5d95).

Not yet decided: whether the branch merges. It awaits the final-reviewer pass and the user's merge approval.

## 1. What was built

| Task | Where | What it does | Commit |
|---|---|---|---|
| ADR-009 and thresholds | `.10x/adrs/ADR-009-competing-makers-field-tuning.md`, `.10x/sanity/phase-4a-thresholds.md` | Competing makers, tuned field as the minimum-epsilon symmetric width, markout at h = 0 against V, runner edge accounting. Thresholds committed alone, before any run. | 975f062, b5d893a (ADR, revisions 2-4), e503dc0 (thresholds) |
| T1 | `apps/runner` | `EdgeAccumulator` and a composite sink (`FanOutSink`): `summary.csv` in both log modes with `edge_fund,inventory_fund` last. | 27005b7 |
| T2 | `tests/` (engine) | Many-seats test (16 makers) and queue-front tests. Bands and minimum counts were written before the first run: priority n_min 1,500, 0.5 +/- 0.0516; fills n_min 1,000, 0.5 +/- 0.0632. Queue tests identify owners through `RestingOrder::agent`. | 27005b7 |
| T3 | `python/src/equilibrium_analysis/` | `phase4a_configs` (canonical text = runner `dump(2)` + newline; reproduces `configs/phase3_f.json` byte for byte), `phase4a_metrics`, `phase4a_roles` (role-based Phase 3 definitions), `phase4a_tune` (matrix, extension, N = 1, analysis). | 38db762 |
| T4 | `phase4a_sanity` and `configs/phase4a/` | The gate and explore modes; the 17 gate configs for w* = 16 (T, H, H-r1..r3, F1, F1*, TC(w') for w' in {1, 2, 3, 4, 5, 6, 8, 10, 12, 20}); advisor review 5 changes. | 0331644 |
| Post-hoc | `phase4a_posthoc` | Report-only breakdown of the attempt-1 H data (section 6). | ec29a83 (code), f9f9647 (results recorded) |

Verification recorded at the time:

- T1 and T2: mutants made and caught: maker shuffle disabled (both queue tests fail); edge at V_{t-1}; H with q_t; resting sign flipped; fan-out dropping a sink. Tests-first is the project rule (CLAUDE.md); the sources I read record the mutants above but do not record, test by test, that each was seen failing first.
- T3: role-based code reproduces the Phase 3 attempt F values (ANCHOR 0.0538, ST3 0.9812, INF-PX 0, MK2-F -4.42). 10 mutants: 9 caught; the survivor (the reserved-range refusal masked by the per-use range) now has its own test.
- Gate module: advisor review 5 CHANGES REQUIRED (2 blocking: replication must use exactly 501-600; a test seed override must never let gate mode run on 1-999 or explore mode on 50,000-50,999), both fixed with tests; confirmed at 874e772. Nothing gated is reachable from explore mode.
- Implementation readings, recorded before the run (decisions.md): the WC-MARKOUT numerator is the runner's `edge_fund` (ACCT ties it to the Python E); ACCT also requires the runner's `inventory_fund` to equal the Python H; explore mode does not compute LOOK; an unevaluable replication CI keeps the item flagged and the verdict INCOMPLETE; w* = 16 and the base grid are module constants.
- Core headers: none changed (ADR-009 s1). The runner changes are not a public header.

## 2. Tuning (seeds 701-900, n = 200, runner at 7d3175b, not dirty)

Rule, fixed in ADR-009 s4 before any run: payoff is the edge E at eta = 0; `g(w) = max over w' of ebar(w', w) - ebar(w, w)`; w* = argmin g, ties to the smaller w. Grid W = {1, 2, 3, 4, 5, 6, 8, 10, 12, 16, 20}, quote_qty 10. The 11 x 11 matrix is 24,200 seed-runs (2m41s at 16 processes) and the N = 1 profile 2,200; 0 refused or failed; MK4 and summary ACCT passed on every run. The edge rule (rerun on {24, 32, 48} if w* or a best response to w* is 20) did not fire: w* = 16 and its best response is 10. Report: `.10x/sanity/phase-4a-tuning-report.md`.

| w | g(w) | best response |
|---|---|---|
| 1 | 1.19792e+06 | 20 |
| 2 | 893864 | 20 |
| 3 | 592612 | 20 |
| 4 | 376298 | 20 |
| 5 | 246780 | 20 |
| 6 | 167932 | 20 |
| 8 | 85835.2 | 20 |
| 10 | 47545.9 | 20 |
| 12 | 28473.8 | 20 |
| **16** | **27914.3** | **10** |
| 20 | 43038.1 | 16 |

**There is no symmetric pure equilibrium on the grid.** The set of widths not rejected as equilibria (no deviation whose Bonferroni CI over 10 deviations lies above 0) is empty. w* = 16 is the minimum-epsilon profile; ADR-009 s4 said "g(w*) > 0 is a possible, honest outcome", and it happened. ebar(16, 16) = -1,398 [-3,781, 842]; mean pnl_fund at (16, 16) = -8,989 [-23,389, 5,126]: the field roughly breaks even, with the CI covering 0.

### The best-response map is an Edgeworth cycle

The relevant part of the matrix (ebar(w', w), rows w' = the deviator, columns w = the field; values as printed in the report):

| w' \ w | 12 | 16 | 20 |
|---|---|---|---|
| 8 | -1.291e+04 | 1.917e+04 | 2.76e+04 |
| 10 | -1.349e+04 | 2.652e+04 | 4.041e+04 |
| 12 | -2.971e+04 | 2.628e+04 | 4.587e+04 |
| 16 | -3750 | -1398 | 5.721e+04 |
| 20 | -1232 | -1579 | 1.417e+04 |

Against any field at 12 or below the best response is 20; against 20 it is 16; against 16 it is 10; against 10 it is 20. On the grid the path 16, 10, 20, 16 closes: undercut, then retreat. That is the pattern of a Bertrand-Edgeworth game, where a fixed quote size (quote_qty 10 is a capacity) can leave no pure equilibrium; ADR-009 s4 named this as possible before the run.

### Near-ties, with the near-tie labelled as within noise

- The rule's choice w* = 16 rests on g(16) = 27,914 [25.6k, 30.1k] against g(12) = 28,474 [23.2k, 34.6k]: a difference far inside the CI widths.
- The best response to 16 is 10 at 26,516 against 12 at 26,281 in-sample; out of sample (the attempt, TUNE-CONF) it is 10 at 28,038 against 12 at 27,817. So the best-response near-tie holds in-sample and out-of-sample. The g near-tie is in-sample only, because only the w* column is rerun on the reserved block.
- The fixed rule's choices (w* = 16, focal baseline 10) stand. They are rule outputs, not claims that 10 beats 12.

### Censoring at 20

- The collusive benchmark (argmax of the diagonal) is 20, and the best single width (N = 1) is 20: both sit at the grid's top edge, and both still rise there, so both are lower bounds.
- The best response to every w <= 12 is 20, the grid edge, so those g values are lower bounds too.
- The extension was not run: the rule did not fire, and running it after seeing the results would be a data-dependent fork. (The extension is a full 14 x 14 rerun of 196 cells.)
- N = 1: edge per run rises monotonically with width, from -414,158 (w = 1) to +93,649 (w = 20); pnl_fund crosses 0 between w = 8 (-20,855) and w = 10 (+1,650).

### Columns w <= 4 depend on the cap

In the columns w <= 4 the informed seats sit at their inventory cap, so those payoffs depend on `inventory_cap` = 10,000. This does not affect (16, 16), where informed RMS inventory is about 1.7k. The column values for narrow fields are artefacts of a parameter that was frozen in Phase 3; read them as "what happens with this cap", not as a property of fixed-spread making.

### The (1,1) decoupling mechanism

Four makers at w = 1 lose about 1.2M each in edge (field total about 4.8M), against 414k for one maker at w = 1: about 12 times the total. Volume is about the same (99.5k against 111k shares, seed 701), but the loss per share is about 9 times larger (-75 against -8.4 ticks); in (1,1) all three informed seats end at the 10,000 cap. Mechanism (advisor review 1, N2; confirmed from the data in review 4): each informed IOC is capped at order_qty 10, so the three informed seats take at most 10 + 10 + 10 = 30 shares of the 40-share wall per step and never clear it; each maker centres on its rivals' best quotes, which at w = 1 are the other makers, so the centre is self-referential and the price decouples from V. (The first wording said "20 + 10 + 5"; the advisor corrected it, section 8.) Nothing here changes w*, which is fixed by the rule.

### SEAT power at w = 16

Per-seed volume-share SD about 0.005, Bonferroni-4 half-width about 0.001 at n = 200 (advisor, before the attempt).

### What the tuning implies, fixed by rules already written

Field T = four makers at 16; TC rows w' in {1, 2, 3, 4, 5, 6, 8, 10, 12, 20} (k = 10); F1* = one maker at 16; 4b's focal eta = 0 baseline is 10, the best response to the field. The field is not an equilibrium: it is exploitable by about 28k per run in edge against ebar(16, 16) = -1.4k.

## 3. Exploration (seeds 501-600, n = 100, runner at 874e772, not dirty)

500 runs (T, H, H-r1, H-r2, H-r3), 0 refused or failed. Explore mode computes only the integrity items and POP-T, and prints ACCT as pass/fail counts; a test enforces that it cannot compute WC-FILLS, WC-MARKOUT, SEAT, TUNE-CONF or any markout. Every integrity item passes in all five configs (ACCT 100/100 each).

POP-T predictions were written before this run (decisions.md), using only tuning-cell (16, 16) on seeds 701-702:

| Item | Prediction (confidence) | Exploration result |
|---|---|---|
| ANCHOR-T | pass (medium) | PASS: -0.078 [-0.129, -0.024] |
| ST3-T | pass (medium) | PASS: pooled 0.9993, worst seed 0.9981 |
| ST1-T | pass (low) | **FAIL: d = ln(mean spread B / A) = -0.031 [-0.053, -0.010]** against the band [-0.05, +0.05]; the estimate is inside the band, the CI's lower end is 0.003 beyond it at n = 100 |
| ST2-T | pass (low) | PASS: 0.014 [0.001, 0.027] |
| CAPSHARE-T | pass (high) | PASS: 0 for every seat |

The ST1-T prediction was wrong at n = 100. By the rule written before exploration, a POP-T failure went to the user before the attempt. At n = 200 the half-width should shrink by about 1/sqrt(2), so the attempt outcome was uncertain, not determined. The user chose to run the attempt with ST1-T declared at risk. Nothing was changed.

## 4. Attempt 1 (seeds 50,300-50,499, n = 200, runner at b3a5d95, not dirty)

3,400 runs (17 configs x 200 seeds), every status `running`, 0 refused or halted. Gate CLI exit code 1; report **GATE: FAIL**. Full tables: `.10x/sanity/phase-4a-attempt1-report.md` (copied from `data/sim_results/phase4a_attempt1/report/gate.md`, gitignored). Hashes: T 65acb9acbc16a694, H 5e1500758e6eeeb9, F1 816fc9c7a98ae7df, F1* 93a3493688934c64, TC(10) 244d9613af5306e2 (all others in the report).

### Integrity: all PASS, not void

CONS, BOOK, MK4, CAP, INF-PX, PAR, ACCT on T, H, H-r1, H-r2, H-r3, F1, F1* (every seed); MK4, CONS-T and ACCT (runner parts) on every TC(w'). No integrity failure, so no void rerun.

### LOOK: PASS, no flag, so no replication

Per-seed total of s q (V_{t+10} - V_t) over the maker's fills, mean over seeds, Bonferroni k = 8 (99.38%); every CI contains 0:

| Config | Seat | Mean | CI |
|---|---|---|---|
| T | 0 | -263.397 | [-1395.74, 888.798] |
| T | 1 | -560.926 | [-1684.22, 586.928] |
| T | 2 | -237.756 | [-1472.26, 1004.71] |
| T | 3 | 161.26 | [-1019.88, 1365.57] |
| H | 0 | -1374.39 | [-5119.1, 2286.68] |
| H | 1 | -1049.2 | [-4504.75, 2298.48] |
| H | 2 | -506.838 | [-1868.87, 854.194] |
| H | 3 | -218.564 | [-554.933, 104.241] |

This is the look-ahead check: the post-fill move has mean 0 by the martingale fact, and a CI excluding 0 would mean something sees the future. None did. (Its false-alarm rate is 5% family-wise by design.)

### WC-FILLS: PASS (the tightest maker gets the most fills)

Per seed, averaged over the four rotations of H; Bonferroni k = 3 (98.33%); every CI strictly above 0.

| Comparison | Fills (w = 1 minus w) | Shares (w = 1 minus w) |
|---|---|---|
| w = 2 | 8949.7 [8915.6, 8982.72] | 74627.2 [74442.1, 74807.1] |
| w = 4 | 13225.4 [13198.3, 13252.6] | 101778 [101462, 102090] |
| w = 8 | 13913.5 [13882, 13944.4] | 106130 [105747, 106528] |

### WC-MARKOUT: FAIL, all three, in the opposite direction

Pooled m_0 = sum s q (V_t - p) / sum q, four rotations, all seeds; the item passes only if the differences m_0(w = 1) - m_0(w) are strictly below 0. Bonferroni k = 3 (98.33%).

| Comparison | m_0(1) - m_0(w) | CI | Result |
|---|---|---|---|
| w = 2 | +6.25745 | [5.93062, 6.58913] | FAIL |
| w = 4 | +13.3003 | [12.1893, 14.3893] | FAIL |
| w = 8 | +9.2681 | [7.90133, 10.5926] | FAIL |

Pooled m_0 per share by width is -3.70 (w = 1), -9.95 (2), -17.00 (4), -12.96 (8). The narrowest maker has the **least** adverse per-share markout, the opposite of the winner's-curse hypothesis. The reversal is real (advisor review 6): c_t, rotation pooling and per-share weighting were checked and ruled out as artefacts. In totals the tightest maker does lose most: mean terminal pnl_mid (MK1) is -393,090 at w = 1, -331,706 at 2, -80,973.7 at 4, -8,827.34 at 8. Post hoc, labelled as such: edge per seed is about -395k at w = 1 against -8.3k at w = 8. The winner's curse as a statement about totals holds; as a statement about per-share markout it fails.

### SEAT: PASS

Each seat's mean share of the four makers' volume (Bonferroni k = 4, 98.75%): 0.249686 [0.248507, 0.250862], 0.250174 [0.249, 0.251418], 0.250235 [0.249073, 0.25148], 0.249905 [0.248738, 0.251061]. Every CI is inside [0.24, 0.26] and, in fact, contains 0.25; the half-width is about 0.0012, so the achieved power is better than the 0.005 trigger. Seat index carries no detectable advantage.

### TUNE-CONF: FAIL, as predicted

Per seed, E of the first maker seat in TC(w') minus E in T (runner `edge_fund`); passes if no CI (Bonferroni k = 10, 99.50%) lies strictly above 0.

| w' | Estimate | CI | Half-width | Result |
|---|---|---|---|---|
| 1 | -262974 | [-267324, -258912] | 4205.76 | PASS |
| 2 | -178867 | [-183070, -174682] | 4193.65 | PASS |
| 3 | -110905 | [-114777, -107199] | 3789.47 | PASS |
| 4 | -62147.5 | [-65667.9, -58786.1] | 3440.9 | PASS |
| 5 | -28514.9 | [-31793.9, -25441.9] | 3176.01 | PASS |
| 6 | -6030.73 | [-9168.34, -2974.53] | 3096.91 | PASS |
| **8** | **+20476.5** | **[17835, 23027.2]** | 2596.08 | **FAIL** |
| **10** | **+28038.2** | **[25625.3, 30206.6]** | 2290.65 | **FAIL** |
| **12** | **+27816.7** | **[25524.3, 29981.5]** | 2228.63 | **FAIL** |
| 20 | -48.1983 | [-2511.08, 2434.12] | 2472.6 | PASS (about 0) |

**Out-of-sample g(w*) = 28,038.2, argmax w' = 10**, against in-sample g(16) = 27,914 with best response 10. The exploitability replicates out of sample, so it is not a selection artefact of the in-sample argmax. The in-sample prediction (advisor review 4) was a paired CI of (10, 16) [25.6k, 30.1k], about 30 SE above 0, and the out-of-sample interval is [25,625, 30,207]. The not-rejected set beside g (ADR-009 s10) is empty (tuning, in-sample, k = 10); out of sample the best response to 16 is 10 at 28,038 against 12 at 27,817, still a near-tie. Per the reading rules, 4b still uses w* = 16 with the out-of-sample g beside it.

### POP-T (T): all PASS

| Item | Estimate | Threshold | Result |
|---|---|---|---|
| ANCHOR-T | -0.0097 [-0.0427, 0.0236] | upper end of the 95% CI <= +0.15 | PASS |
| ST1-T | -0.0057 [-0.0197, 0.0083] | 95% CI inside [-0.05, +0.05] | PASS (the n = 100 exploration failure did not recur) |
| ST2-T | 0.0036 [-0.0051, 0.0125] | as ST1-T | PASS |
| ST3-T | pooled 0.9993 (worst seed 50305: 0.9982) | pooled >= 0.99, every seed >= 0.95 | PASS |
| CAPSHARE-T | 0 for each of the three informed seats | < 0.5 | PASS |

Reported, T market: mean spread 10.99 ticks, depth 205.9 (bid + ask), 2.55 trades per step.

### Reading rules applied

The gate passes only if every integrity item, WC-FILLS, WC-MARKOUT, SEAT, TUNE-CONF and every population item pass. It does not. The attempt is not void, so there is no attempt 2 and 50,500-50,699 is released to later phases (thresholds line 194): it stays inside the reserved range, no longer tied to 4a. No threshold changed. Nothing was re-tuned.

## 5. REF-V against the ADR-009 s8 expectations, and INF-DRIFT

ADR-009 s8, stated before any run: |ref - V| in T at least as large as in F1, most strongly if w* is 1 or 2, because four makers centring on each other rebuild a common wall and the price may move less per unit of informed flow; and informed inventories can drift while ANCHOR's late-over-early ratio passes. The thresholds file states the direction as d >= 0 for T against F1*. Per seed d = ln(mean |ref - V| in T / in the comparison config), steps 1,001-10,000, 0 seeds excluded:

| Contrast | Regime | d [95% CI] | Expected d >= 0 |
|---|---|---|---|
| T against F1* | quiet | -0.00573 [-0.00850, -0.00306] | **fails** (slightly) |
| T against F1* | stressed | +0.0505 [0.0416, 0.0591] | holds |
| T against F1 | quiet | +0.0704 [0.0589, 0.0819] | holds |
| T against F1 | stressed | -0.294 [-0.319, -0.271] | **fails** |

Levels of mean |ref - V| in ticks (quiet / stressed): T 7.14 [7.10, 7.18] / 25.55 [25.00, 26.11]; F1 6.68 [6.59, 6.77] / 35.21 [33.75, 36.79]; F1* 7.18 [7.14, 7.21] / 24.24 [23.77, 24.72]. Phase 3's F (DX-3) was 6.71 / 33.75: F1's quiet level agrees; 33.75 sits at the low end of F1's stressed CI.

Reading: the prediction "T at least as large as F1" is wrong where it matters. Four makers at 16 keep the price **closer** to V under stress than one maker at 2 (stressed -0.294 against F1). The (1,1)-type decoupling did not occur at (16, 16). Against F1* the number-of-makers contrast is about 0 in quiet steps and small and positive under stress.

INF-DRIFT (reported only): informed inventory drift in T, ln(mean |q| in B / mean |q| in A), per seat: agent 1 +0.737 [0.632, 0.840], agent 2 +0.704 [0.598, 0.809], agent 3 +0.545 [0.432, 0.657]. Post hoc, labelled: this is about the +0.63 that sqrt(t) diffusion gives for windows A and B, so informed inventory keeps growing through the run, and ANCHOR-T passes with it. The sign matches ADR-009 s8's warning that informed inventories can drift while ANCHOR passes; it is not a failure at 10,000 steps with cap 10,000 (cap share 0), and it is a reason to re-check at any longer horizon.

## 6. The WC-MARKOUT decomposition and the post-hoc breakdown

### 6.1 The decomposition ADR-009 s6 fixed in advance

Per share, s (V_t - p) = s (c_t - p) + s (V_t - c_t), with c_t the reference price at the end of step t - 1 (an approximation: the reference at the start of the arrival phase is not logged). The first term is the spread captured, the second the adverse selection. Pooled over the four rotations:

| Width | Spread part | Adverse part | Total (95% CI) |
|---|---|---|---|
| 1 | +1.13 | -4.83 | -3.70 [-3.81, -3.58] |
| 2 | +2.15 | -12.10 | -9.95 [-10.34, -9.58] |
| 4 | +4.27 | -21.26 | -17.00 [-17.99, -16.00] |
| 8 | +8.23 | -21.19 | -12.96 [-14.14, -11.76] |

The spread part grows with the width, as built. The adverse part grows faster up to w = 4, then plateaus (w = 8: -21.19). This is the explanation offered by ADR-009 s6, not a pass.

Pre-stated mechanism (ADR-009 s6): a lag-0 seat reaches a quote at c + w only if V - c >= w + 3, so wider fills are selected on larger mispricing. The data bound it: |E[s(V - c)]| <= E|V - c|, so the mispricing at w = 4 and w = 8 fills averages at least 21 ticks, three times T's quiet level of 7.1.

Withdrawn (advisor review 6): an earlier sentence said the width-1 maker's uninformed flow dilutes its adverse selection. Seed 50,300's counts point the other way: informed fills are 72% at w = 1, 61% at 2, 50% at 4 and 33% at 8. The small per-share adverse part at w = 1 is because an informed fill at the touch needs only about 4 ticks of mispricing.

### 6.2 The post-hoc breakdown (all of 6.2 is post hoc: report only, no gate role, no thresholds, no verdicts, no new seeds)

Why it exists: the gate reading ended with a mechanism that was partly hypothesis ("fills at wider widths need earlier same-step arrivals to clear the inner levels (sweeps)" was unmeasured; the w = 8 plateau was unexplained). The advisor (review 6, item 7) asked for a breakdown, with the expectations written before computing. The expectations were committed first (9750859); the code is ec29a83; the results and their comparison are f9f9647. It reads the same attempt-1 H data that produced the failure, so it is a second look at the reserved block, chosen because of what the first look showed. Output: `data/sim_results/phase4a_attempt1/posthoc/posthoc.md` (gitignored). Intervals are seed-cluster percentile bootstraps (10,000 resamples, seed 20261113, level 0.95).

| | Expectation (written first) | Result | How it did |
|---|---|---|---|
| (a) | By incoming counterparty: for every width the informed per-share adverse part is larger in magnitude than the noise one; the informed share of fills falls with width and the institutional share rises. | Informed share of fills 0.72 (w = 1), 0.60 (2), 0.50 (4), 0.35 (8); institutional 0.011, 0.036, 0.15, 0.28. Informed adverse part larger in magnitude than noise at every width except lag-20 at w = 1 (+1.19 [1.00, 1.37]). Institutional adverse part about 0 or positive at every width (w = 8: -0.48 [-2.03, +1.05]). | **Mostly held.** The exception: at the touch the lag-20 seat trades on a stale signal and loses. |
| (b) | By regime at step t: wide-width fills concentrate in stressed steps; within each regime the adverse part still grows with width from 1 to 4, so no Simpson reversal (medium confidence). | Share of fills in stressed steps 0.10, 0.18, 0.32, 0.41. Adverse part, quiet: -3.5, -7.3, -10.4 (w = 1, 2, 4); stressed: -14.3, -31.5, -43.3. | **Held, no Simpson reversal.** The regime mix explains part of it: in quiet steps the total per share is -2.42 at w = 1 against -2.35 at w = 8, about equal. At w = 2 and 4 the reversal also shows within each regime. |
| (c) | Sweep indicator (share of a width's fills that come after a same-step, same-side trade at a better price) rises with width, is low at w = 1, and is above 0.5 at w = 4 and 8 (low confidence). | Same-step, same-account fill at a strictly better price before the fill: 0.9% of w = 1 fills, 38% at w = 2, 67% at w = 4, 81% at w = 8. | **Held**, with the same-account reading. The same-side reading without the account condition is about 1 at w >= 2 by construction, because noise is one account (account 0). |
| (d) | Median |V_t - c_t| at fills rises with width. | Median 6.3, 9.1, 13.6, 18.9 ticks; q90 18.7, 36.5, 70.4, 83.2. | **Held.** |
| (e) | The informed cap share in H is about 0. | 0.000812, 0.000433 and 0 for the three informed seats (largest 0.000812). | **Held.** |

Further numbers from the counterparty table, adverse part s(V - c) per share, by width 1, 2, 4, 8:

| Counterparty | w = 1 | w = 2 | w = 4 | w = 8 |
|---|---|---|---|---|
| noise | +3.07 | -1.05 | -9.73 | -26.25 |
| informed lag 0 | -12.46 | -19.94 | -39.11 | -48.03 |
| informed lag 5 | -10.36 | -19.39 | -40.31 | -47.45 |
| informed lag 20 | +1.19 | -19.68 | -43.87 | -49.12 |
| institutional | +4.47 | +2.96 | +2.94 | -0.48 |

Noise fills at deep widths also carry a large adverse part (-26.25 at w = 8): a deep fill is selected on mispricing whoever the counterparty is. Institutional fills have an adverse part of about 0 or positive at every width, and their share rises with width (0.28 at w = 8), which supports, but does not prove, the hypothesis that the w = 8 plateau comes from the institutional share rising.

**Sweeps are now measured, not only a hypothesis,** with a limit: the trade log has no order ids, so "same account, same side, strictly better price earlier in the step" cannot separate one order that walked several levels from several orders by one account. The indicator shows that deep fills usually come after a same-step better-priced trade by the same account; it does not by itself identify what kind of order caused it.

Reading (post hoc): a deep quote fills mostly as the tail of a same-step sweep, in steps where the reference sits far from V (often stressed). So per share it is selected on mispricing, from noise and informed flow alike. The narrowest maker trades with everyone, including stale lag-20 flow, at small mispricings. That is why the winner's-curse prediction fails per share, while in totals the narrowest maker loses most. This is a description of where the fills come from, selected on a variable (V - c) that the maker cannot see; it is not a causal identification, and no alternative explanation was tested against it.

### 6.3 Markouts at other horizons and against the reference (reported)

Pooled m_h per share against V for H seat 0 (width 1) at h = 1, 10, 50, 100: -3.69713, -3.7087, -3.71014, -3.62414, close to m_0 as the martingale fact requires (all CIs overlap m_0 = -3.69613). Against the reference price at h = 10 ("ref10", the practitioner's markout): H seat 0 -0.677 [-0.705, -0.651], seat 1 -2.39 [-2.48, -2.30], seat 2 -4.54 [-4.78, -4.30], seat 3 -2.80 [-3.16, -2.45]; T seats 0-3 +4.89, +4.83, +4.85, +4.88. In T the observable markout is positive while m_0 is -0.3 to -0.46: the practitioner's number and the gate's number have different signs there, and differ by several ticks in H. That matters for 4b (handoff, item iv).

## 7. MK2 and SEAT-EDGE in T

- MK2 (mean pnl_mid_T / mean maker volume, ticks per share, a heuristic bound in a multi-maker field, reported not gated): T seats -0.833 [-4.05, 1.96], -0.673 [-3.62, 2.05], +0.929 [-1.96, 3.51], -0.232 [-2.93, 2.28]; every upper end is far below the 16.5 bound. T breaks even in per-share terms, about -0.8 to +0.9 ticks. In H: -3.68 [-4.64, -2.79] (w = 1), -10.32 [-12.92, -8.05] (2), -16.20 [-22.31, -10.75] (4), -13.89 [-22.29, -5.57] (8).
- SEAT-EDGE (pooled runner edge_fund per share by seat in T, reported not gated): -0.300 [-0.669, 0.073], -0.460 [-0.861, -0.050], -0.428 [-0.831, -0.024], -0.373 [-0.774, 0.033], about -0.3 to -0.46 per share and similar across seats. The seat CIs overlap; seat 1 and seat 2 CIs exclude 0 individually, with no multiplicity correction, so they are not read as a finding. Together with SEAT (volume share 0.25 per seat), no seat effect is detected.
- ACCT ties the runner's edge_fund to the Python E and E + H to final pnl_fund for every maker in every full-log seed.

## 8. Seeds and the forking paths

Every look at data that fed a decision, or could have, is listed. Reserved seeds (50,000-50,999, ADR-006 note) are used for attempts only. The thresholds file was committed alone (e503dc0) before any run.

| # | When | Look | Seeds | What was evaluated | Outcome | Decision made after it |
|---|---|---|---|---|---|---|
| 1 | Before the matrix | Timing | 901-999 | 99 seeds x 1 cell; projection of the whole tuning workload | 0.0455 s per seed-run single-process; projection below 6 h at every process count, so the ADR-009 s7 fallback did not fire (0.83 h at 1 process, 0.13 h at 8, about 0.1 h at 16) | Tune on 701-900 at n = 200, 16 processes. No statistic. |
| 2 | Plumbing | Run-and-analyze path | 901-905 | 2 x 2 sub-grid of the tuning harness against the real runner (Python API; the CLI refuses 901-999 for the matrix by design) | Numbers meaningless (n = 5), not used | None |
| 3 | Plumbing | In-memory gate computation | 901-905 | The driver ran the gate and explore analysis in memory on 10,000-step runs of every gate config, before the brief was narrowed | It printed only each item's status word and whether each estimate was a number, None or NaN. **No value was read, reported or written to a file.** | The brief was narrowed (section 9, failure 2) |
| 4 | Plumbing | Integrity-only dry run | 901-905 | Real output through the input checks and the integrity items only; the gated statistics exercised on synthetic worlds whose CSV headers and run_meta keys are tested equal to a real runner output | 17 of 17 configs pass every integrity item; no input problems | Proceeded to exploration |
| 5 | Tuning | Matrix and N = 1 | 701-900 | 24,200 matrix runs and 2,200 N = 1 runs, once, by the rule of ADR-009 s4 | w* = 16; no symmetric pure equilibrium; censoring at 20; (1,1) decoupling | Advisor review 4; TUNE-CONF predicted to fail; user chose to run the attempt anyway |
| 6 | After tuning | Advisor's checks of the tuning data | cell (16, 16) on 701-702; edge identity by hand on cell (1, 1) seed 701; volume and per-share loss at (1,1) vs N = 1 on seed 701 | The POP-T predictions used only this evidence | Predictions written before exploration | POP-T predictions (ANCHOR-T pass, ST3-T pass, ST1-T and ST2-T pass low confidence, CAPSHARE-T pass high) |
| 7 | Exploration | T, H, H-r1..r3, integrity and POP-T only | 501-600 | 500 runs; ACCT as pass/fail counts; no maker statistic computed (test-enforced) | ST1-T FAIL at n = 100 (-0.031 [-0.053, -0.010]); everything else passes | User: run attempt 1 with ST1-T declared at risk; nothing changed |
| 8 | Attempt 1 | The gate | 50,300-50,499 | 17 configs x 200 seeds = 3,400 runs, once | GATE FAIL (TUNE-CONF, WC-MARKOUT) | No attempt 2; 50,500-50,699 released to later phases |
| 9 | After the attempt | REPRO, byte compare | 1-10 | `configs/phase3_f.json` at 3120adb and at b3a5d95, `--log full` | 30 of 30 byte-identical; parents.csv 10 of 10 identical; run_meta differs only in git_commit | Disclosed as a **process failure**: it was required before the attempt (section 9, failure 1) |
| 10 | After the attempt | Post-hoc WC breakdown | 50,300-50,499, the H data again | Counterparty, regime, sweeps, |V - c| quantiles, cap share, with expectations committed first (9750859) | Section 6.2 | None. Report only. Feeds 4b's carry-forward notes. |

Counts: four plumbing looks (rows 1-4) with no statistic read; one tuning pass on 701-900; one exploration pass on 501-600; one gate pass on 50,300-50,499 plus one post-hoc pass over its H data. The exploration seeds 1-999 are now used up except 901-999 (plumbing). Next free exploration and tuning seeds: 1,000-49,999 (ADR-009 s7, ADR-006 note).

What was decided after seeing data: the user's decisions to run the attempt with failures declared (rows 5 and 7); the post-hoc breakdown (row 10, chosen because of the WC-MARKOUT failure); the 4b carry-forward notes (handoff). What was not changed after seeing data: w*, H, F, every threshold and statistic, the grid. The edge rule did not fire, and the extension was deliberately not run afterwards.

## 9. Process failures

1. **REPRO was run late.** The thresholds file required REPRO before the attempt: `configs/phase3_f.json`, seeds 1-10, byte-identical `market.csv`, `agents.csv` and `trades.csv` at 3120adb and at the attempt build, any difference explained before the attempt. It was not run before attempt 1 (found in advisor review 6, blocking) and was run afterwards, then disclosed. Result: 30 of 30 byte-identical, `parents.csv` 10 of 10; `run_meta.json` differs only in `git_commit`; the 3120adb runner writes no `summary.csv` in full-log mode, as expected, since T1 added it. No C++ under `core/` changed between 7d3175b (tuning), 874e772 (exploration) and b3a5d95 (attempt), so the three builds share one engine, and the check confirms the engine matches Phase 3. The late result did not change anything, but it did not do its job of guarding the attempt in advance: had it failed, the difference would have been found only after the attempt.
2. **A dry-run brief that overreached.** The first brief asked a driver for a gate-mode dry run on plumbing seeds 901-905, reporting structure only. The thresholds file gives plumbing no statistic, so real values from 901-905 must not go through the gated statistics. The orchestrator narrowed it (decisions.md, "Dry run correction"): real output goes only through input checks and integrity items; the gated statistics are exercised on synthetic worlds. Before the narrowed brief reached it, the driver had already run the gate and explore analysis in memory on 901-905 and printed only status words and whether estimates were numbers, None or NaN. No value was read, reported or written. Disclosed, and no such look affects any decision, but the correction was needed because the brief was wrong, not because the driver erred.
3. **Wording in decisions.md that the advisor corrected.**
   - "20 + 10 + 5" for the shares the informed seats take from the 40-share wall at (1,1): corrected to 10 + 10 + 10 = 30 of 40 (advisor review 4, item 2).
   - The sentence that the width-1 maker's uninformed flow dilutes its adverse selection: withdrawn (review 6); the counts show informed fills are 72% at w = 1, the highest share.
   - The sweep mechanism for deep fills was written as if established; it is a hypothesis, unmeasured, until the post-hoc breakdown measured it (review 6, item 2).
   - The attempt entry omitted INF-DRIFT, the s8 REF-V evaluation, the not-rejected set beside g and the "released" wording for 50,500-50,699 (review 6, item 3); added.

## 10. Limitations and what is not done

1. The field is not an equilibrium: exploitable by about 28k per run in edge. Every 4b result is against a field at 16 that a width-10 maker beats by 28,038 [25,625, 30,207] per run in edge.
2. g near-tie: w* = 16 rests on g(16) 27.9k against g(12) 28.5k, within noise.
3. The collusive benchmark, the best single width and every best response to w <= 12 are censored at 20 and are lower bounds. The extension was not run (it would have been a data-dependent fork).
4. The columns w <= 4 depend on `inventory_cap` = 10,000 (informed seats at the cap).
5. The field is tuned at eta = 0 and in population F only. ADR-006 asks for an informed-heavy and an informed-light regime; no informed-light population exists yet (P-on is not anchored), to be settled before Phase 6's first test run (ADR-009, Consequences).
6. The WC-MARKOUT mechanism is qualified. The post-hoc breakdown describes where fills come from; it does not identify cause, and the w = 8 plateau explanation (institutional share) is supported, not shown.
7. The markout at h = 0 uses c_t at the end of step t - 1, an approximation of the pre-trade reference.
8. The informed inventory in T keeps growing (INF-DRIFT +0.55 to +0.74); verified to 10,000 steps only.
9. ST1-T failed at n = 100 (exploration) and passed at n = 200 with a CI of [-0.0197, 0.0083] against [-0.05, +0.05]; its outcome depends on n and on the block.
10. Phase 3's limitations still hold (ST3-F fails in F; b01 one out-of-sample test; the OrderId gap side channel).

Not done: the final-reviewer pass on the branch; user approval and merge into `master`; CI on the final HEAD (not recorded in the sources I read; check before merge).

## 11. Interview questions

1. **"Your gate failed twice. Why is this a Phase 4a you can defend?"**

   TUNE-CONF failed because the field I tuned is not an equilibrium: there is no symmetric pure equilibrium on the grid, and the best response to 16 (a width of 10) gains 28,038 [25,625, 30,207] per run out of sample. The advisor predicted that from the tuning data before any reserved run, I wrote it down, and the user chose to run the attempt anyway; that makes it a documented failure, not a pass. WC-MARKOUT failed in the direction I did not predict. The spec's sanity text has three clauses: the tightest maker gets the most fills (pass), the worst post-trade markout (fail, all three comparisons), and results do not depend on seat index (pass). I did not change a threshold, a width or a config after seeing the reserved block.

2. **"Why is the narrowest maker the least picked-off per share?"**

   Because depth, not width, selects the mispricing. Per share the adverse part is -4.83 at w = 1, -12.10 at 2, -21.26 at 4 and -21.19 at 8. A quote at c + w is reached by a lag-0 seat only if V - c >= w + 3, so a deep fill is selected on large mispricing: median |V - c| at fills is 6.3, 9.1, 13.6 and 18.9 ticks. In the post-hoc breakdown, deep fills mostly come as the tail of a same-step sweep (0.9% of w = 1 fills have a same-account better-priced fill earlier in the step, 38% at w = 2, 67% at 4, 81% at 8) and in stressed steps (share of fills in stressed steps 0.10, 0.18, 0.32, 0.41). Noise fills at w = 8 carry -26.25, so it is not only an informed effect. The width-1 maker trades with everyone, including stale lag-20 flow at small mispricings (+1.19), which is a different thing from the "dilution" sentence I withdrew: informed fills are 72% of w = 1 fills, the highest share. In totals the width-1 maker loses most (edge per seed about -395k against -8.3k at w = 8), so the winner's curse holds in totals and fails per share. The post-hoc reading is descriptive; I did not test an alternative explanation.

3. **"Why is there no equilibrium?"**

   With a fixed quote size of 10 shares, undercutting wins the volume only until the rival's capacity is exhausted, so a Bertrand-Edgeworth game can have no pure equilibrium. ADR-009 s4 said that before the run. The best-response map shows it: 20 against any field at 12 or below, 16 against 20, 10 against 16, 20 against 10; the path closes on the grid. The not-rejected set is empty at Bonferroni k = 10. I searched only symmetric pure profiles on an 11-point grid with N = 4; I did not look for asymmetric or mixed equilibria, and the top of the grid is censored, so I cannot say what happens above 20.

4. **"What does TUNE-CONF failing mean for 4b?"**

   It means the three fixed makers at 16 are exploitable, and a width-10 maker gains about 28k per run against them in edge. So an adaptive maker that beats the field at 16 has beaten a field a fixed width of 10 also beats; the honest comparison is against the focal best response of 10, with 12 as a pre-registered sensitivity row because the two are a near-tie in-sample and out-of-sample. The rule fixed in advance does hold: 4b still uses w* = 16, with the out-of-sample g(w*) = 28,038 beside it, and compares against 10. The baseline is a lower bound, because the best response to every w <= 12 is the censored edge 20.

5. **"Doesn't running an attempt you predicted would fail waste a reserved block?"**

   It spent one reserved block (50,300-50,499) on a failure already predicted. That was the user's decision, taken after advisor review 4, to run the attempt as fixed in the thresholds with the failure declared (the same handling as Phase 3's ST3-F). What the block bought: SEAT, LOOK, WC-FILLS, WC-MARKOUT and POP-T can only be tested there, and TUNE-CONF returned a measured out-of-sample g instead of an in-sample prediction. The cost is real: 500 reserved seeds remain and 4b needs 400 (handoff).

6. **"Is the post-hoc breakdown a forking path?"**

   Yes, labelled as one. It is a second look at the reserved block's H data, chosen because of what the first look showed. I limited it by committing the expectations before computing (9750859), by giving it no thresholds, no verdict and no new seeds, and by keeping its results out of the gate reading. Four of its five expectations held and one mostly held. It cannot change the gate verdict and does not.

7. **"What would you do differently?"**

   Run REPRO before the attempt, as the thresholds file required; I would put it first in the attempt script so the attempt cannot start without it. Pre-register a grid that reaches above 20 (for example the {24, 32, 48} extension in the base grid), because the whole matrix took 2m41s at 16 processes and the censoring at 20 left the collusive benchmark and every best response to w <= 12 as lower bounds that I could not later refine without a data-dependent fork. State the winner's-curse check both per share and in totals before running: the spec's wording is ambiguous, ADR-009 chose per share, and the result differs between them. Specify the sweep indicator and the counterparty split as report-only items in the thresholds file, so the mechanism is measured before the gate rather than after it. And write the brief for the plumbing dry run from the thresholds file's plumbing rule, not from the gate's list of items.

8. **"How do you know seat index does not matter?"**

   Three layers. The engine reshuffles the makers every step from their own stream, and the shuffle and queue-front tests check it. SEAT tests the outcome: every seat's volume share is 0.2497-0.2502 with CIs of half-width about 0.0012, inside [0.24, 0.26] and containing 0.25. SEAT-EDGE per share (-0.30 to -0.46) is similar across seats, not gated. What SEAT cannot show is the absence of an effect smaller than the CI width.
