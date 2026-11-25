# Phase 2 follow-up: long-horizon spread drift (ST1-LH) — definitions and reading

**Status:** fixed 2026-11-25 after advisor review (Opus, CHANGES REQUIRED, 5 blocking, all applied),
committed on its own before any run. Never edited after the run;
the result is reported as it is (hard rules 6 and 7).
**Origin:** Phase 2 exit review item 4 (`.10x/reviews/phase-2-exit-review.md`). In attempt 1
the ST1 CI excluded 0 in both configs: N 0.0141 [0.0049, 0.0238], M 0.0050 [0.0003, 0.0097]
(`d = ln(mean spread B / mean spread A)`, windows 1,001-4,000 and 7,001-10,000). The gate
passed (equivalence band ±0.05), but a +1.4% shift over 6,000 steps is detectable and
unexplained. Projected linearly it is about +25% over 100,000 steps, and the Phase 8 demo runs
without a step limit.
**Role:** a diagnostic, not a gate. It decides whether Phase 3 starts or the drift is
investigated first.

## Why the true slope should be 0

Without informed traders the book never sees `V` (ADR-003); the reference price is driven by
noise flow alone. Noise limit offsets, sizes, arrival rate and lifetimes are in ticks, shares and
steps, and nothing in the noise model scales with the price level or with time. Order lifetimes
have mean 30 steps, so any start-up transient should be gone well before step 2,000. So the
expected slope of the mean spread against time is 0 after burn-in.

## Seeds, configs, build

- **Seeds:** 301 to 400 (n = 100), exploration range 1-999 (ADR-006). Seeds 1-300 were used in
  Phase 2 exploration. The reserved block 50,000-50,999 is not touched.
- **Configs:** `configs/phase2_noise_only.json` (N) and `configs/phase2_one_maker.json` (M),
  unchanged, run with `--steps 50000 --seeds 301..400 --log full`. The config hashes are
  recorded in the result.
- **Build:** `gcc-release` runner built from a clean tree at the commit that adds this file or a
  later one that does not touch `core/`, `io/` or `apps/`; `run_meta.json` must not report
  `-dirty`. `git diff 9c43bb6 -- core/ io/ apps/` is recorded (expected empty; any change is listed
  with its reason). The effective config differs from attempt 1's only in `run.steps`.
- **Prefix check:** LH4 compares with attempt 1 only if the first 10,000 steps of a 50,000-step
  run are the same draws as a 10,000-step run on that seed. This is checked, not assumed: seed 301,
  config N, is also run at 10,000 steps and its `market.csv` must equal rows 1-10,000 of the
  50,000-step run. If it differs, LH4 is reported as not comparable with attempt 1.
- **Analysis:** market-level quantities only (`market.csv`, `run_meta.json`; `agents.csv` only
  for CONS). No maker PnL, fill or inventory number is computed for this diagnostic. The LH entry
  point reads `agents.csv` only through the CONS function and cannot call any maker function (a
  test enforces this, as for `explore`).
- **Analysis code fixed before the run:** the LH1-LH5 code is written and tested first: synthetic
  paths with a known slope recover it, and a planted transient shows in LH3. It is committed
  together with an entry in `decisions.md` (this file's commit, the analysis commit, the runner
  commit, the expected effective config) before any run. Its window bounds, burn-in and
  regression are those stated here and are not changed after the run.

## Windows

- Burn-in: steps 1 to 2,000, excluded.
- Windows k = 0..15: steps 2,001 + 3,000k to 5,000 + 3,000k (16 windows of 3,000 steps covering
  2,001-50,000 exactly).
- Spread in a window: mean of `best_ask - best_bid` over the steps of the window with both sides
  present (as ST1). Depth in a window: mean of `bid_depth + ask_depth` over every step (as ST2).

## Statistics

Per seed and config, the ordinary least-squares slope `b` of `y_k = ln(mean spread in window
k)` on `k` (k = 0..15), converted to a rate per 10,000 steps: `r = b x 10,000 / 3,000`.
Bootstrap of the mean over seeds: percentile, 10,000 resamples of seed indices, bootstrap seed
20261113 (ADR-006).

| Id | Statistic | Role |
|---|---|---|
| LH1 | mean `r` for the spread, per config | decides the reading below |
| LH2 | the same for depth | same band and reading as LH1 |
| LH3 | the same slope fitted on windows 0-7 and on windows 8-15 separately, spread, per config | reported: a transient shows up as a first-half slope with a second-half slope near 0 |
| LH4 | ST1's `d` on these seeds (windows 1,001-4,000 and 7,001-10,000 of the same runs) | reported: does the attempt-1 shift replicate on fresh seeds |
| LH5 | pooled mean spread and depth per window (16 values per config) | reported |
| INT | CONS and MK4 as in `phase-2-thresholds.md` | must pass in every seed; a failure means a bug, the run is invalid, the bug is fixed and recorded, and the run is repeated on the same seeds 301-400 |
| ST3-LH | ST3 over 2,001-50,000 (pooled >= 0.99, every seed >= 0.95), per config | reported; an ST3 failure caps that config's cells at inconclusive (a cell that reads material drift stays material drift; an ST3 failure only prevents "no material drift") and is never grounds to discard the run |

A seed with a window that has no step with both sides present makes LH1 unevaluable in that
config. It is never dropped or imputed: LH1 in that config reads inconclusive, and the count is
reported.

## Band and reading, fixed in advance

**Band:** `r` in [-0.01, +0.01] per 10,000 steps, i.e. at most about 10% drift over 100,000 steps.
Attempt 1's shift corresponds to about +0.023 per 10,000 steps in N, outside the band.
Chosen for later phases' runs: 0.01 per 10,000 steps is a 1% shift over a 10,000-step run, five
times inside ST1's ±0.05. This result covers 50,000 steps only; it is not evidence about an
unbounded demo, whose horizon is a Phase 8 limitation.

Expected precision (N): attempt 1's ST1 CI half-width 0.0095 gives sd(d) ≈ 0.048, so the
per-window sd of `y` is about 0.034. With Σ(k - 7.5)² = 340, sd(b) ≈ 0.0018 per seed, sd(r) ≈
0.0061, and the CI half-width of LH1 is about 1.98 x 0.0061 / 10 ≈ 0.0012 (about 0.0006 in M),
assuming independent windows. Autocorrelated windows widen it; 0.0015 is the planning figure. The
band is decidable at n = 100.

The reading is taken over four cells (LH1 and LH2, in N and in M), each classified as below. The
overall reading is the worst cell, ordered material drift > inconclusive > no material drift. N is
the primary config. M's spread is held near `2 x half_spread_ticks` by the maker, so a pass in M
never offsets a result in N.

- **No material drift:** the 95% CI lies inside [-0.01, +0.01] in that cell. If every cell reads
  this, Phase 3 starts. A cell whose CI also excludes 0 is recorded as a detectable but small
  drift, with its number and its projection over 100,000 steps, in the limitations list.
- **Material drift:** the CI lies entirely outside the band (low > +0.01 or high < -0.01) in that
  cell. Phase 3 does not start. The mechanism is investigated first (advisor, call point 3) and
  the user decides.
- **Inconclusive:** any other case in that cell (the CI crosses a band edge, an unevaluable seed,
  or an ST3 failure in that config). Reported to the user, who decides. At most one extension is
  allowed, decided now: seeds 401-500, analysed together with 301-400 (n = 200) under the same
  band and reading, run only if the user asks for it. Its result is final.

LH3 and LH4 never change the LH1/LH2 reading.

- LH3: a first-half slope with a CI excluding 0 and a second-half CI inside [-0.01, +0.01] points
  to a slow transient; the burn-in of later phases' checks is revisited then, not here.
- LH4: a CI excluding 0 while LH1 reads no material drift is recorded as "the attempt-1 shift
  replicates but does not persist (transient or window-A effect)".
