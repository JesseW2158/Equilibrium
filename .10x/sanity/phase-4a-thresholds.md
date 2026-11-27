# Phase 4a sanity checks: definitions and thresholds

**Status:** fixed 2026-11-26, after ADR-009 was accepted (advisor pre-phase review and re-review on
Opus) and after an advisor review of this file (review 3: CHANGES REQUIRED, 5 blocking, 12
non-blocking, all applied; confirmation review: one more blocking item and one non-blocking item, both applied);
record `.10x/reviews/phase-4a-advisor-reviews.md`. Committed on its own before any
exploration, tuning or reserved run. Never edited after a run on a reserved block. A failure is
reported as it is (hard rules 6 and 7).
**Spec:** section 7, Phase 4a: "Sanity: the tightest maker gets the most fills and the worst
post-trade markout (the winner's curse); results do not depend on seat index. Tuned field widths
chosen here on training seeds." ADR-003, ADR-004, ADR-006 (note 2026-11-26), ADR-009.

## Seeds

| Use | Seeds | Log |
|---|---|---|
| Plumbing, timing, debugging (no statistic) | 901-999 | any |
| Tuning matrix and N = 1 profile (ADR-009 s4) | 701-900 (fallback 701-800, s7) | summary |
| Exploration: analysis end to end on real data | 501-600 | full |
| Gate attempt 1 | reserved 50,300-50,499 (n = 200) | per config, below |
| Void rerun only | reserved 50,500-50,699 | as attempt 1 |

The analysis code refuses any other range for each use (seed-range guard), and always refuses
1,000,000 and up. Every run is recorded in `decisions.md` with config hashes and commit.

## Setup, fixed now

- `steps = 10,000`. Windows as Phase 2/3: A = steps 1,001-4,000, B = 7,001-10,000; burn-in
  1-1,000 excluded where a window or "steps 1,001-10,000" is named.
- Every config: F's market and noise blocks and F's four trader seats, unchanged and first, in F's
  order (informed lag 0, lag 5, lag 20, institutional), then the maker seats
  (`fixed_spread_maker`, `quote_qty = 10`), produced by the Python generator (ADR-009 s2-s3).
- Grid W = {1, 2, 3, 4, 5, 6, 8, 10, 12, 16, 20}; extension {24, 32, 48} by ADR-009 s4's edge rule.
- **T** = four makers at w*. **H** = makers at 1, 2, 4, 8; **H-r1** = 2, 4, 8, 1; **H-r2** = 4, 8,
  1, 2; **H-r3** = 8, 1, 2, 4. **F1** = one maker at w = 2. **F1*** = one maker at w*.
  **TC(w')** = maker seats w', w*, w*, w* (the first maker seat deviates), for every w' in the grid
  in use, w' != w*.
- Bootstrap (every CI below): percentile, 10,000 resamples of seed indices (cluster = seed), seed
  20261113 (ADR-006). Differences between makers or configs use the same resampled seed indices.
  Ratios of sums are recomputed inside each resample. A maker with zero volume in a resample makes
  its pooled ratio undefined there; such resamples are dropped and counted, and if more than 1% are
  dropped the item is reported as unevaluable (a failure).
- Bonferroni: a family of k intervals uses level 1 - 0.05 / k for each.
- Tolerance for accounting ties: `|lhs - rhs| <= 1e-6 * max(1, |final_cash| + |q_T V_T| + |E| + |H|)`.
  For a sum over accounts, `|sum| <= 1e-6 * max(1, sum over accounts of (|final_cash| + |q_T V_T| +
  |E| + |H|))`, applied separately to `edge_fund` and to `inventory_fund`.
- **Runner output:** the runner writes `summary.csv` (with `edge_fund`, `inventory_fund`) in both
  log modes; in `--log full` a composite sink (`CsvFullSink` + `SummaryAccumulator` +
  `EdgeAccumulator`) writes it beside the per-step files (ADR-009 s1, revision 4). Every E used by a
  gate statistic, TUNE-CONF's T baseline included, is the runner's `edge_fund`; the Python E from full
  logs is used only in ACCT.
- **Default window and sources:** where no window is named, a statistic covers all steps 1-10,000.
  A maker's fills and shares are the last row's `fills` and `volume` in `agents.csv` (equal to the
  count and qty sum of `trades.csv` rows with `resting_agent` = the maker; makers are never incoming,
  since `maker_marketable = 0`), or `fills` and `volume` in `summary.csv` for summary-log configs.
- **Bootstrap mechanics:** `metrics.bootstrap_ci` (a fresh `numpy.random.default_rng(20261113)` per
  interval, equal-tailed percentile, `numpy.quantile` default method).
- **F1* when w* = 2:** F1* is F1 (run once, reported under both names).
- **Input checks** (the analysis refuses to evaluate otherwise): every config's hash equals the
  committed one; each TC(w') differs from T only in the first maker seat's `half_spread_ticks`;
  H-r1..H-r3 are the cyclic rotations of H; the trader seats are identical to F's and first; every
  gate config has the same 200 seeds. A seed whose status is not `running` is not an input error: it
  fails MK4, and the attempt is void.

## Tuning (before the attempt; ADR-009 s4, fixed there and summarised here)

Matrix `ebar(w', w)` on 701-900, deviator in the first maker seat; `g(w) = max_{w'} ebar(w', w) -
ebar(w, w)`; `w* = argmin g`, ties to the smaller w; edge rule and stop condition as ADR-009 s4.
The timing projection on 901-999 and the process count are recorded in `decisions.md` before the
matrix runs. The tuning analysis applies MK4 and the summary-mode ACCT checks to every matrix and
N = 1 run and refuses to compute g if any fails; a halted run stops tuning. w*, the matrix, g, the best-response map, the not-rejected set (Bonferroni over the
deviations in the grid in use) and the collusive benchmark are recorded in `decisions.md` before
any exploration run on 501-600 and before any reserved run. Gate configs are then committed in
canonical form.

## Exploration (501-600, after tuning)

H, its three rotations and T at w* run with `--log full`, to run the analysis end to end ("T at
w*" supersedes ADR-009 s7's "provisional width"). **Explore mode computes only the integrity items
and POP-T, and prints ACCT as pass/fail counts only** (its Python E per maker is the WC-MARKOUT
numerator); a test enforces that it cannot compute WC-FILLS,
WC-MARKOUT, SEAT, TUNE-CONF or any markout, except through the replication rule below after a gate
failure. Nothing seen in exploration changes w*, H, F or any threshold.

## Checks on the reserved block

**REPRO, before the attempt:** `configs/phase3_f.json` on seeds 1-10 gives byte-identical
`market.csv`, `agents.csv` and `trades.csv` at 3120adb and at the attempt build; any difference is
explained in `decisions.md` before the attempt.

Gate configs and logs: T, H, H-r1, H-r2, H-r3, F1, F1* with `--log full`; every TC(w') with
`--log summary`.

### Integrity

Scope by log mode. Full-log configs (T, H, H-r1, H-r2, H-r3, F1, F1*), every seed: CONS, BOOK, MK4,
CAP, INF-PX, PAR, ACCT (all parts); LOOK on T and H only. Summary-log configs (every TC(w')), every
seed: MK4; CONS-T (from `summary.csv`: `final_inventory` and `final_cash` each sum to 0 over
accounts, exactly); ACCT's runner parts only. An item not listed for a log mode is not computed for
it and is not a failure.

| Id | Statistic | Pass if |
|---|---|---|
| CONS | as Phase 2, from `agents.csv` (inventories and cash each sum to 0 every step) | every step |
| BOOK | `best_bid < best_ask` whenever both exist, from `market.csv` | every step |
| MK4 | as Phase 2; plus `maker_marketable`, `rejected_orders`, `rejected_cancels` = 0 and status `running` in `run_meta.json` | every seed |
| CAP | as Phase 3 | every step |
| INF-PX | as Phase 3 | every trade |
| PAR | as Phase 3 | every closed parent |
| ACCT | per account: runner `edge_fund + inventory_fund = final_pnl_fund`; sums over accounts of `edge_fund` and of `inventory_fund` = 0; and, full-log configs, Python E from `trades.csv` + `market.csv` equals `edge_fund` and `sum over fills of q s (V_T - p) = final_pnl_fund` for every maker; all within the tolerance above | every seed |
| LOOK | per maker in T and in H (8 makers): per-seed total `sum over its fills with t + 10 <= T of s q (V_{t+10} - V_t)`; CI of the mean over seeds, Bonferroni k = 8 | every CI contains 0 |

### Winner's curse (H and its rotations)

Per seed, each width's value is the average over H, H-r1, H-r2, H-r3 (fills and shares), or the
sum over the four (markout numerator and denominator).

| Id | Statistic | Pass if |
|---|---|---|
| WC-FILLS | per seed, fills(w=1) - fills(w) and shares(w=1) - shares(w) for w = 2, 4, 8 | for each metric, all three CIs (Bonferroni k = 3) strictly above 0 |
| WC-MARKOUT | pooled `m_0 = sum s q (V_t - p) / sum q` over all fills of the width (four rotations, all seeds); differences m_0(w=1) - m_0(w) for w = 2, 4, 8 | all three CIs (Bonferroni k = 3) strictly below 0 |

Stated now (ADR-009 s6): WC-MARKOUT may fail for a structural reason; a failure is reported with the
decomposition `s (c_t - p) + s (V_t - c_t)` by width as the explanation offered, not as a pass.

### Seat (T)

| Id | Statistic | Pass if |
|---|---|---|
| SEAT | per seed, each maker seat's share of the four makers' total shares traded (seeds with zero maker volume excluded and counted; if more than 1% of seeds are excluded, SEAT is unevaluable and fails); mean over seeds | every seat's CI (Bonferroni k = 4) inside [0.24, 0.26] |

delta = 0.01, reason fixed now (advisor estimate, re-review): per-seed share sd is about
sqrt(0.25 x 0.75 / k) with k, the contested fill events per seed, in the thousands, so about 0.01;
across 200 seeds the SE is about 0.0007 and the Bonferroni-4 half-width about 0.002. delta = 0.01 (a
4% relative advantage) is tight and still safe. If the achieved half-width exceeds 0.005, the
estimate was wrong, and that is reported. Reading: a CI that excludes 0.25 is handled by the
replication rule; a CI containing 0.25 but reaching outside [0.24, 0.26] is inconclusive and fails
SEAT as unpowered, not as a seat effect. Reported, not gated: edge per share by seat in T; H's
rotations by maker position.

### Tuning confirmation (reserved)

| Id | Statistic | Pass if |
|---|---|---|
| TUNE-CONF | per seed, E of the first maker seat in TC(w') minus E of the first maker seat in T | no CI (Bonferroni k = number of w') lies strictly above 0 |

Reported: the out-of-sample g(w*); the not-rejected set (from tuning, in-sample: only the w* column
is rerun); every TUNE-CONF CI half-width, since a pass with wide CIs means only "no profitable
deviation detected at this n".

### Population (T)

| Id | Statistic | Pass if |
|---|---|---|
| ANCHOR-T | Phase 3 ANCHOR-F definition, on T | upper end of the 95% CI of mean d <= +0.15 |
| ST3-T | Phase 3 ST3-F definition, on T | pooled >= 0.99, every seed >= 0.95 |
| ST1-T, ST2-T | Phase 2 ST1, ST2 definitions and bands, on T | as Phase 2 |
| CAPSHARE-T | each informed seat's share of steps 1,001-10,000 at `|q| = inventory_cap`, pooled | < 0.50 for every seat (Phase 3 exploration target) |

ST1-T and ST2-T are added to POP-T beyond ADR-009 s10's list, because stationarity with four makers
is not inherited from F (ADR-009 revision 4 records it). CAPSHARE-T is expected to pass trivially at
cap 10,000 and is kept for continuity with Phase 3; the decoupling signal of ADR-009 s8 is informed
inventory drift, reported below.

Expected, stated now: ST3-T passes (four makers repost 40 shares a side every step; an informed IOC
at p = 0.5 never empties a side); not guaranteed (an institutional child, 50 shares plus any
rolled-over remainder, at offset 10, can clear a side).

### Reported only

- Mean |ref - V| over steps 1,001-10,000, quiet and stressed: per seed `d = ln(mean_T / mean_F1*)`
  (the number-of-makers contrast) and `ln(mean_T / mean_F1)` (continuity), by regime, mean and 95%
  CI; seeds with no stressed step in 1,001-10,000 are excluded and counted. F1's levels next to
  Phase 3 DX-3 (6.71 / 33.75). Expected, stated now: T at least as large as F1* (d >= 0).
- Informed inventory drift in T: per informed seat, per seed `ln(mean |q| in B / mean |q| in A)`,
  mean and 95% CI (seeds with a zero mean in A excluded and counted).
- Markouts at h = 1, 10, 50, 100 against V (post-fill move) and at h = 10 against the reference
  price, per maker in H and T; the decomposition by width.
- MK1 and MK2 per maker (MK2 is a heuristic bound in a multi-maker field, ADR-009 s10).
- Spread, depth and trades per step in T; the N = 1 profile from tuning.

## Reading, fixed now

- **The gate passes** if every Integrity item, WC-FILLS, WC-MARKOUT, SEAT, TUNE-CONF and every
  Population item pass.
- **Void:** a failure of CONS, CONS-T, BOOK, MK4, CAP, INF-PX, PAR or ACCT is a bug, not a result.
  The attempt is void (its other numbers reported, marked void), the bug is fixed and recorded, and
  the attempt reruns on 50,500-50,699. Before the rerun, at the fixed build: REPRO, the tuning runs
  on 701-900 (matrix, extension if used, N = 1) and the 501-600 exploration runs are rerun. If any
  tuning `summary.csv` differs, w*, the matrix and everything derived from them are recomputed by
  ADR-009 s4's rule with no other choice, recorded in `decisions.md`, and the gate configs
  recommitted, all before any run on 50,500-50,699. If the rerun is also void, Phase 4a stops and
  goes to the user; no other reserved block is used for 4a without the user's decision. If attempt 1
  is not void, 50,500-50,699 is released to later phases.
- **Replication rule** (a LOOK CI that excludes 0, or a SEAT CI that excludes 0.25, whether or not
  it lies inside [0.24, 0.26]): for each flagged interval, the same statistic for the same unit
  (LOOK: same config, T or H, same maker seat index; SEAT: same maker seat index) is recomputed on
  the 501-600 runs (n = 100) as a 95% percentile CI, no Bonferroni. It replicates if that CI excludes
  the null value on the same side. If any flagged unit replicates, the attempt is void; if no code
  defect is then found, 50,500-50,699 is not used, and Phase 4a stops and goes to the user. A cause voids
  the attempt only if it is a code defect shown by a test that fails before the fix and passes after,
  recorded in `decisions.md` with the commit; such a defect voids the attempt whatever the
  replication outcome. Otherwise the flag is recorded as a false alarm and the results stand: LOOK
  counts as passed for the gate verdict (reported as "flagged, not replicated"), and SEAT is read by
  its band.
- **Everything else is reported as found.** No re-tuning of widths, of H or of F after the reserved
  block is seen; no attempt 2. TUNE-CONF fails: 4b still uses w*, with the out-of-sample g(w*)
  reported beside it. ANCHOR-T fails: goes to the user before 4b starts. A failure not explained in
  one pass goes to the advisor. Thresholds are never changed.
