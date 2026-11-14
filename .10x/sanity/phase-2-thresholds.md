# Phase 2 sanity checks: definitions and thresholds

**Status:** fixed 2026-11-13 after the Phase 2 header review (advisor items 1-3, 14).
Committed on its own, before any run on a reserved block. Never edited after a run on a
reserved block; a failure is reported as it is (hard rules 6 and 7).
**Spec:** section 7, Phase 2: "Sanity, over at least 100 seeds: depth and spread are
stationary; the maker's mean PnL is small and positive with no drift correlated to
inventory." ADR-002 (stationarity gate), ADR-006 (seeds, bootstrap; reserved range note).

## Seeds and attempts

- **Reserved range:** seeds 50,000 to 50,999 are reserved for sanity confirmations (see the
  note in ADR-006). No exploratory run, tuning run or learning run ever uses them.
- **Attempt k** (k = 1, 2, ...) of this check uses the block 50,000 + 100(k-1) to
  50,099 + 100(k-1), n = 100. Attempt 1 is 50,000 to 50,099.
- **Exploration** (choosing the noise defaults before an attempt, and re-tuning them after a
  failed one) uses seeds 1 to 999 only. Its target is stated here: ST1-ST3 and the noise
  activity in config N (trades per step >= 0.2). Exploration never looks at maker PnL, and
  the maker's parameters below are fixed now and never varied in exploration.
- Every attempt is recorded in `decisions.md` with its config hashes, the commit, and its
  result. A failed attempt stays in the walkthrough with its numbers.

## Setup, fixed in advance

- **Configs**, committed in canonical form before the attempt:
  - **N** (noise only): `configs/phase2_noise_only.json`, no seats.
  - **M** (one maker): `configs/phase2_one_maker.json`, the same market and noise, plus one
    `fixed_spread_maker` seat with `half_spread_ticks = 2`, `quote_qty = 10`.
  - Both: `steps = 10,000`; market and noise at the defaults in `config.hpp` as they stand
    when the configs are committed.
- **Build:** the runner from the commit that records the configs, `--log full`.
- **Windows:** burn-in = steps 1 to 1,000, excluded. Window A = steps 1,001 to 4,000;
  window B = steps 7,001 to 10,000.
- **Bootstrap:** percentile, 10,000 resamples of seed indices, bootstrap seed 20261113
  (ADR-006). A ratio of means is recomputed inside each resample, seeds resampled jointly.
- All quantities come from the end-of-step snapshot (`market.csv`, `agents.csv`).
  `ref_t` is the reference price at the end of step `t`; `q_t` the maker's inventory then.

## Checks

### Run integrity (configs N and M)

| Id | Statistic | Pass if |
|---|---|---|
| CONS | Computed in Python from `agents.csv`, independent of the C++ asserts: inventories sum to 0 and cash sums to 0 over all accounts | every step of every seed |
| MK4 | Engine status and the `EngineStats` expected-zero counters (`maker_marketable`, `rejected_orders`, `rejected_cancels`) | status `Running` and all counters 0 in every seed |

### Stationarity (configs N and M, each)

| Id | Statistic | Pass if |
|---|---|---|
| ST1 | Per seed, `d = ln(mean spread in B / mean spread in A)`, spread = ask - bid over the steps of the window with both sides present | 95% CI of mean `d` lies inside [-0.05, +0.05] |
| ST2 | Per seed, `d = ln(mean depth in B / mean depth in A)`, depth = bid_depth + ask_depth, every step of the window | 95% CI of mean `d` lies inside [-0.05, +0.05] |
| ST3 | Share of steps 1,001 to 10,000 with both sides present | pooled over seeds >= 0.99, and >= 0.95 in every seed |

A ratio within about 5% between the second and the last third of a run is the operational
meaning of "stationary": depth neither builds up nor drains away. Nothing in the noise model
scales with the price level, so the true ratio should be 1. The price level itself is a
random walk without informed traders (ADR-002) and is not tested. The CI-inside-a-band form
means a check with too little precision fails rather than passes.

### Maker (config M)

Decomposition of the maker's PnL marked to the reference price, per seed (an exact
identity):

- inventory component `I = sum over t = 2..T of q_{t-1} * (ref_t - ref_{t-1})`;
- spread component `S = pnl_mid_T - I`.

`I` is what the maker earns from holding inventory while the price moves after it acquired
it. With no informed traders nothing should predict the price, so `I` should have no drift.
`S` holds the spread earned net of the price impact within the step of each fill.

| Id | Statistic | Pass if |
|---|---|---|
| ACT | Maker activity | every seed has at least one fill and a non-constant `q` over steps 1,001-10,000, and the mean number of maker fills per seed is >= 500. A seed failing this counts as an ACT failure, never as a correlation of 0 |
| MK1 | Terminal `pnl_mid` (the spec's wording) | 95% CI of the mean lies strictly above 0 |
| MK1b | `S` | 95% CI of the mean lies strictly above 0 |
| MK2 small | `mean(pnl_mid_T) / mean(maker volume)`, ticks per share traded | upper end of its 95% CI <= `half_spread_ticks + 0.5` = 2.5. More than the quoted half-spread per share on average would mean an accounting or matching bug |
| MK3 no drift with inventory | `mean(I) / mean(S)` | 95% CI lies inside [-0.25, +0.25]: the inventory component's drift is at most a quarter of the spread income. If mean `S` <= 0 the ratio is not interpretable and MK3 fails |

Reported with no threshold: per-seed Pearson correlation of `q_{t-1}` with
`ref_t - ref_{t-1}` (mean and CI); means and CIs of `S` and `I`; mean terminal inventory;
maker volume and fills; `pnl_fund` (not a performance number here, because without informed
traders the price does not track `V`); mean spread, depth per side and trades per step in
both configs.

## Reading, fixed in advance

- The gate passes if CONS, MK4, ST1-ST3 (both configs), ACT, MK1b, MK2 and MK3 pass.
- MK1 is reported but is not part of the gate. The fixed-spread maker has no inventory
  control, so its inventory is an unbounded random walk and `I` has a large variance across
  seeds. "MK1 fails, MK1b passes" is reported as exactly that: spread income positive, total
  PnL not distinguishable from zero at n = 100.
- If a gate check fails, the numbers are reported, the noise defaults may be re-tuned on
  seeds 1-999 against the exploration target above, and the next attempt uses the next
  reserved block. A failure I cannot explain in one pass goes to the advisor (spec 5, call
  point 3). Thresholds are never changed.
