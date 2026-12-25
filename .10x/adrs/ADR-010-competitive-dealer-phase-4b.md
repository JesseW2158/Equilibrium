# ADR-010: The competitive dealer in Phase 4b: composition, observability, fixed parameters, and the seat swap

**Status:** Accepted (Phase 4b, 2026-11-26; advisor review 3 APPROVE, its five notes applied). Revision 3. Revision 2 followed the advisor's pre-phase review
(Opus; CHANGES REQUIRED, 8 blocking, 15 non-blocking, all applied). Revision 3 follows the re-review (CHANGES REQUIRED, 4 new
blocking, 6 non-blocking, all applied). Record in `.10x/reviews/phase-4b-advisor-reviews.md`.
Sections 1 and 7 change public headers, with the orchestrator's approval on acceptance.
**Date:** 2026-11-26
**Spec:** sections 4.5-4.7, 4.11, 6, 7 (Phase 4b); ADR-001, ADR-003, ADR-004, ADR-005, ADR-006 (notes of 2026-11-26), ADR-007, ADR-009

## Context

Phase 4b builds the adaptive maker's quote model (ADR-007): `QuotePolicy`, `QuoteBuilder`, a
volatility estimator, an adverse-selection (markout) estimator, order-flow imbalance, and the
placement rule.

- **The spec's tests:**
  - the reservation price falls as inventory rises;
  - quotes are never tighter than the floor;
  - improve, join and behind land on the right tick against the best rival;
  - the no-rival fallback;
  - quotes never cross;
  - each piece matches hand-computed values.
- **The spec's sanity check:** a seat swap against the tuned fixed-spread maker in the fixed field. Lower mean squared inventory is expected, and the PnL difference is reported whatever it is.
- There is no learner in 4b (Phase 4c).

**What Phase 4a hands over** (handoff; advisor review 6, section 4):

- **The field** is three fixed-spread makers at 16, in population F, at 10,000 steps.
  - It is not an equilibrium. A single maker gains about 28k in edge per run by moving to 10 (TUNE-CONF failed, as predicted).
  - **The focal baseline is a fixed-spread maker at 10**, the eta = 0 best response on the grid (ADR-006 note). 12 is a near-tie.
  - Both are lower bounds, because the best response to every w <= 12 is the censored grid edge 20.
- **Adverse selection rises with depth.** In H, the adverse part of m_0 is -4.83, -12.10, -21.26 and -21.19 ticks per share at w = 1, 2, 4 and 8.
- **The observable markout is biased.**
  - In T, the h = 10 markout against the reference is +4.83 to +4.89 per share, while m_0 against V is -0.3 to -0.46.
  - The reference lags V: |ref - V| is 7.1 ticks quiet and 25.6 stressed in T.
- **The best rival is often a noise order.**
  - Noise limit sizes are log-normal, around 10 shares; offsets are exponential with mean 4 ticks.
  - The makers at 16 sit behind the noise orders, and the book is one-sided in about 2% of steps.

**Open since Phase 0 and Phase 2:**

- `ref(t)` at the start of the arrival phase cannot be seen through `BookView`, and neither can the series the volatility estimator needs.
- ADR-007's skew moves a quote only when the floor binds.
- Whether small rival levels count.
- That `a` is near 0 with informed traders off.

## Decision

### 1. Observability: a public pre-arrival reference series (public header change)

- **What the engine records.** `pre_arrival_ref[t]` is `OrderBook::referencePrice()` after every maker has acted in step t and before any arrival.
  - It is read between the maker phase and the arrival phase (`core/src/engine.cpp`).
  - `referencePrice()` is const and reads only the best prices and the last trade.
- **It is public.** A continuous observer of the book sees it. It carries nothing about V or about any agent's identity, so ADR-003 holds.
- **`BookView::preArrivalReferences()`.** A span over `pre_arrival_ref[1..t-1]` at any act in step t, by a maker or a trader.
  - The current step's value is never included, so every agent sees the same series, whatever its shuffle position.
  - The name differs from `ParentRecord::arrival_reference`, which is the reference at the trader's own act.
  - A `BookView` constructor overload keeps every existing call site compiling unchanged.
- **In the logs.**
  - `StepSnapshot` gains `pre_arrival_ref`.
  - The runner writes it as a new last column `pre_arrival_ref` of `market.csv`.
  - The Python readers are updated in the same commit.
- **REPRO** (section 9) checks two things: every pre-existing file is byte-identical, and every pre-existing column of `market.csv` is byte-identical.
- **Memory.** 8 bytes per step: 80 kB at 10,000 steps, 8 MB at the 1,000,000-step maximum.
- **No RNG draw** is added or moved.
- *Rejected:* the reference each maker sees at its own act. It depends on the shuffle position, so two identical dealers would measure different `a` and `sigma`.
- *Known feedback:* the series includes the dealer's own quotes, so a skewed dealer moves the mid, which moves `sigma` and so `kappa`. This is reported (section 6). *Alternative recorded:* a per-agent series of `bestExcluding(self)` before arrivals, which has no feedback but is not one public series.

### 2. Composition: the placement is shifted by the reservation offset (settles ADR-007 open item 1)

**Definitions.**

- **Mid and value estimate:** `m0 = mid(bestExcludingSelf)` when both rival sides exist, and `m = m0 + beta * OFI`.
- **Fallback chain (ADR-007 item 1):** when either side is empty, `m0` comes from the chain: last trade, then the previous `m0`, then the opening price. Falling back to the previous `m0` (not the previous `m`) avoids counting `beta * OFI` twice.
- **Reservation price:** `r = m - kappa * q`, with `q` in lots and `kappa = s * gamma * sigma^2 * h`, where `s` is the skew multiplier.
- **Floor:** `w = max(f * a, 0.5)`, where `f` is the floor multiplier.
- **Placement:** `d` is +1 for improve, 0 for join and -1 for behind.
- **Shift:** `shift = r - m0 = beta * OFI - kappa * q`. The shift does not depend on `m0`.

On each side that has a rival:

- `bid = min( floor(rival_bid + d + shift), floor(r - w), rival_ask - 1 )`
- `ask = max( ceil(rival_ask - d + shift),  ceil(r + w),  rival_bid + 1 )`

The post-only term is dropped on a side whose opposite rival side is empty.

On a side with no rival:

- the bid is `floor(r - w - default_markup)` and the ask is `ceil(r + w + default_markup)`;
- the post-only bound against the other rival side still applies when that side exists;
- with one rival side, `m0` enters only through the floor and the fallback quote.

**Rounding (ADR-001, kept strictly).** Bids are floored and asks ceiled.

- When `shift` is not an integer, the quote is one tick wider than its real-valued target: `width = rival width - 2d + 1`, when neither the floor nor the post-only bound binds.
- So "join" joins on one side and sits one tick behind on the other, and "improve" improves on one side and joins on the other.
- This is stated, not hidden. The tests pin both the integer and the fractional case.
- The share of steps with a fractional shift is reported.
- *Rejected:* rounding `shift` to an integer on both sides. That would make one side up to half a tick more aggressive than its target, against hard rule 1, and would need an ADR-001 exception for no gain in safety.

**Conversion.** Every double-to-`Price` conversion is finite-checked and saturating, as `saturatingPrice` in `fixed_spread_maker.cpp`. A side whose price is not `isValidPrice` is not quoted.

**Why this composition.** A long maker shifts both quotes down by `kappa * q` whether or not the floor binds, which is the Ho-Stoll mechanism. The floor and post-only still bound each side, and with `w >= 0.5` a bid and ask can never collide.

*Rejected:*

- ADR-007 as written: skew moves only when the floor binds, so a dealer behind the noise quotes would never skew.
- ADR-007's alternative: it moves only the unloading side.

**Order lifecycle.** The dealer cancels and reposts both quotes every step, as the fixed-spread maker does (spec 4.5, 4.6). This is tested. Keeping unchanged orders would gain queue priority that B10 lacks, and would confound volume and INV-BASE.

### 3. Rival levels: no minimum size (settles ADR-007 open item 2)

- A rival is any price level in `bestExcludingSelf()`.
- Noise limit orders are about the size of `quote_qty`, and the inside level fills first whatever its size.
- *Reported:* the share of steps in which the best rival level has less than `quote_qty` shares.

### 4. Parameters fixed by rule, never by the dealer's PnL

Every number is either a convention stated here, or a property of the market measured on exploration seeds in the dealer-free arms B10 and B10-off (section 5). The measurement mode accepts only those configs and computes no PnL. No dealer runs in the market outside plumbing seeds 1,900-1,999, and there only for integrity, timing and the floor counter. No dealer PnL, edge or markout is read anywhere before the gate.

**Timing used below.** `OFI_W(t)` uses tape trades in steps t-W to t-1, the dealer's information at its act in step t. A markout observation from step t is `pre_arrival_ref[t+h] - pre_arrival_ref[t]` against the passive side. It enters the estimator at the dealer's act in step t+h+1.

| Parameter | Value or rule |
|---|---|
| `quote_qty` | 10 shares (equal to the field) |
| `h` (markout and holding horizon) | 10 steps (the 4a practitioner horizon) |
| OFI window `W` | 10 steps |
| `beta` | OLS slope of `pre_arrival_ref[t+h] - pre_arrival_ref[t]` on `OFI_W(t)`, pooled over B10 measurement seeds. A Python test on a synthetic tape shows that step-t trades do not enter `OFI_W(t)` |
| `sigma` prior | root-mean-square of `pre_arrival_ref[t+1] - pre_arrival_ref[t]`, pooled over B10 measurement seeds (RMS, because the estimator is an EWMA of raw squares) |
| `sigma` estimator | EWMA of squared first differences, half-life 100 steps, starting from the prior |
| `a` prior | the volume-weighted mean of all markout observations on the B10 tapes, pooled, computed by the C++ estimator through a runner tool (no Python re-implementation) |
| `a` EWMA | volume-weighted: an observation of `n` shares has weight `1 - (1 - 1/N)^n`, with N = 1,000 shares. The memory in steps that this implies on B10 volume is reported |
| `gamma` | `kappa` = 1 tick per lot at the `sigma` prior, with s = 1, so `gamma = 1 / (sigma_prior^2 * h)` and `kappa = s * sigma^2 / sigma_prior^2` (`h` cancels; the real convention is "1 tick per lot") |
| `default_markup` | 1 tick |
| Inventory limit | 1,000 shares (100 lots), a safety bound; the share of steps in which it binds (room on a side below `quote_qty`, section 6) is reported |
| 4b's dealer point | placement join, s = 1, f = 1 (ADR-007's model without multipliers) |
| 4c grid | placement {improve, join, behind} x s in {1, 4} x f in {1, f_high}; the skew values are a convention, not derived from ADR-005's `lambda`. `f_high` comes from the distinctness rule below |

**The adverse-selection estimator ignores order grouping, and loses nothing by it.**

- The public tape has no order ids, so "one observation per aggressor order" (ADR-007) cannot be rebuilt.
- Every aggressor in step t on side s has the same markout value.
- With weight `1 - (1 - 1/N)^n`, updates of n1 and n2 shares with the same value equal one update of n1 + n2 shares.
- So the estimator takes one observation per (step, side), at that side's total aggressor volume.
- A property test checks this equivalence.

**Distinctness of the 4c grid (decided before any dealer runs in the market).**

- **Shadow quotes, at the focal seat's real act.** A runner tool builds the seats with `makeSeats(config, market)`, so every other seat comes from the same code path, and wraps the focal seat with a decorator through the engine's `SeatFactory`. The decorator forwards `act()` and `onFill()` to the real `FixedSpreadMaker`, so B10's path is unchanged and common random numbers hold. Inside the same `act()` call, it evaluates the 12 strategies on the same `BookView` (the real `bestExcludingSelf()`, `preArrivalReferences()` and tape), at fixed q in {-5, 0, +5} lots, with the real `QuoteBuilder` and estimators. There is no approximation and no header change.
  - The quote is a pure function of state and view (section 9), so the inputs are the same for all 12.
  - A test checks that the decorated B10 run reproduces B10's outputs byte for byte.
- **The rule.**
  - Two strategies are distinct if their bid or ask differs in at least 10% of steps at some q.
  - Skew and placement pairs must be distinct.
  - For the floor, `f_high` is the first of {2, 4, 8} for which every pair that differs only in `f` is distinct.
  - If none passes, `f_high` = 8 and the floor dimension is reported as inert in 4c.
- The result is recorded in `decisions.md` before the thresholds file.
- *Clarification, 2026-12-01 (before any run on 1,000-1,299; disclosed below):*
  - **Candidates.** The tool evaluates 24 candidates: 3 placements x s in {1, 4} x f in {1, 2, 4, 8}. The 4c grid is the 12 strategies with f in {1, `f_high`}.
  - **The rule for `f_high`.** `f_high` is the first candidate in {2, 4, 8} that passes both conditions:
    - every pair that differs only in `f` (1 against `f_high`) is distinct;
    - every pair that differs only in placement, or only in `s`, is distinct at f = 1 and at f = `f_high`.
  - **If no candidate passes both**, `f_high` = 8 for A-NULL's bound (the most conservative choice). The 4c grid is then flagged "not fully distinct", and the 4c header review decides it with the user. Nothing is changed to make it pass.
  - **Why this was added:** a plumbing check of the tool, run during implementation, showed that a larger f can make placement inert. It used seed 1,900, 2,000 steps, TC_10 and placeholder (not measured) dealer parameters. In that check, placement pairs differed in about 61-78% of acts at f = 1, 31-44% at f = 2, 8-12% at f = 4 and about 1% at f = 8.
    - The rule as written required placement pairs to be distinct but did not say at which f.
    - The observation involves no payoff, and it comes from a plumbing seed with placeholder parameters. It is disclosed here because it informed this clarification.

### 5. The seat swap

All arms use population F at 10,000 steps, traders first, then makers. Each arm has three fixed makers at 16 plus one focal seat:

| Arm | Focal seat | Population | Log | Role |
|---|---|---|---|---|
| D | dealer at 4b's point | F | full | the adaptive maker |
| D0 | dealer with s = 0 (no skew) | F | full | the skew-off contrast |
| B10 | fixed-spread maker at 10 (= TC(10)) | F | full | the spec's tuned baseline |
| B12 | fixed-spread maker at 12 | F | summary | sensitivity row (carry-forward i) |
| D-off | dealer at 4b's point | F with inert informed seats | full | the a-near-0 check |
| B10-off | fixed-spread maker at 10 | F with inert informed seats | full | measurement and power only (seeds 1,000-1,199) |

- **Inert informed seats.** `entry_threshold_ticks = 10,000` (the most `validate` allows) and `exit_threshold_ticks = 0`, at the same seat indices. Seat indices and arrival slots are then unchanged, so the institutional coins and the arrival shuffles match those of the F arms, and D-off is paired with D. An integrity item checks that the inert seats have zero fills.
- **Pairing.** Arms are paired by seed (common random numbers, ADR-004). The field is the same in every arm, and seats are reshuffled every step.
- **Why D0.** A dealer that trades less holds less inventory, whatever its skew, so "lower mean squared inventory than B10" could pass for an unrelated reason. D0 keeps the quote model and the inventory limit and removes only the skew, so INV-SKEW is the fair test of the mechanism.

### 6. Gate and readings (numbers in `.10x/sanity/phase-4b-thresholds.md`, committed alone before any run)

**Integrity (zero tolerance).**

- From Phase 4a: CONS, BOOK, MK4, CAP, INF-PX, PAR, ACCT, LOOK and CONS-T. Each is scoped by log mode as in 4a.
- **LOOK in 4b:** h = 10, per focal seat in the full-log arms. These are the dealer in D, D0 and D-off and the fixed maker in B10, so k = 4, Bonferroni within LOOK's own family as in 4a.
- New items:
  - **DL-POST:** the dealer never takes liquidity. Checked from `trades.csv`: the dealer is never the incoming agent.
  - **DL-CROSS:** the dealer never crosses itself, implied by MK4 (self-trade cancellations count in `maker_marketable`) and BOOK.
  - **DL-INERT:** the inert informed seats have zero fills in D-off.
- **DL-FLOOR** is covered by unit tests and a per-seat counter of floor violations (section 7), which must be 0.

**Gated family**, m = 3, each one-sided at alpha = 0.05 / 3, with a bootstrap over seed pairs as in 4a:

- **INV-SKEW (mechanism):** `mean_sq_inventory`, D minus D0, paired. The upper bound must be below 0. This is expected to be a large effect; it checks that the mechanism works and is not evidence of benefit.
- **INV-BASE (the spec's sanity):** `mean_sq_inventory`, D minus B10, paired. The upper bound must be below 0. Reading rules:
  - If D's volume share is below B10's, a pass is reported as "consistent with Ho-Stoll, confounded by lower volume".
  - If D's inventory limit binds in more than 1% of steps, a pass is reported as confounded by the limit, which B10 does not have. "Binds" means the room on a side is below `quote_qty`, so the size is reduced or the side is suppressed. The statistic is the point estimate of the across-seed mean of each seed's share. Also reported: the share of steps with B10's |q| > 990 (limit minus `quote_qty`), where the same limit would have bound for B10.
- **A-NULL (ADR-007's check):** in D-off, the one-sided upper bound of the across-seed mean of the raw (untruncated) statistic must be at most **0.5 / f_max ticks**.
  - The statistic is the whole-run volume-weighted mean of the markout observations with step t >= 501 and t + h <= T. It is computed by the same runner tool and C++ estimator as the `a` prior, from D-off's logs: per-step aggressor quantity by side from `trades.csv`, and `pre_arrival_ref` from `market.csv`. By the grouping argument of section 4, the estimator is market-wide, so this equals the dealer's own observations.
  - `AdverseSelectionEstimator` exposes its observation stream (value and shares). Its EWMA and the runner tool both use that one stream.
  - Cross-check: the dealer's own raw mean after the burn-in is in its `dealers` diagnostics, and must equal the tool's value within floating tolerance (an integrity item, DL-ANULL-TIE).
  - *Clarification, 2026-12-01 (implementation):* the dealer's last act is in step T and feeds step T-1, so its own mean covers t + h <= T - 1. The tool therefore writes two sums. `a` covers t + h <= T and is the gated A-NULL statistic. `a_dealer_timing` covers t + h <= T - 1 and is what DL-ANULL-TIE compares with run_meta, at 1e-9 relative. The definitions are unchanged; only the tie is stated on the matching window.
  - f_max is `f_high` from section 4.
  - *Why this bound:* since `w = max(f * a, 0.5)`, a mechanical `a` below 0.5 / f_max cannot move any quote of any grid strategy. The bound is fixed here, before the `a` prior is measured.
  - *Reported only:* the ratio to D's statistic, its raw sign, and D's raw statistic.

**Predictions.** A prediction for each gated item is written in `decisions.md` before the attempt (4a process rule). A D-over-B10 PnL gap larger than the thresholds file states triggers an advisor review, as too good to be true.

**Reported, not gated:**

- D minus B10 and D minus B12, in `pnl_fund` and in the edge E. This is the spec's "reported whatever it is", and a null or negative result is reported as it is.
- D's m_0 and its decomposition (ADR-009 s6).
- D's own m_0 against the market-wide `a`.
- The bias of D's `a` against the V-based adverse part.
- Volume share.
- The shares of steps in which: the floor binds, the fallback is used, the inventory limit binds, the best rival is under `quote_qty`, and the shift is fractional.
- D's `sigma` against the prior and against D0, and the quantiles of `kappa` and `|shift|`.
- **POP-D:** ANCHOR, CAPSHARE and ST3, with Phase 3's definitions, in D and D0. D quotes inside B10 and the field, and review 6 (v) asks for a re-check in any narrower field. An ANCHOR failure goes to the user before 4c.
- B10 against TC(10)'s 4a value. The seeds differ, so this row is unpaired and uses a Welch interval.

**Power.** Only the per-seed sd of the A-NULL statistic is read from the dealer-free B10-off tapes (1,000-1,199), not its mean.
- **Target:** the one-sided half-width `z_{1-0.05/3} * sd / sqrt(n)` is at most half the bound 0.5 / f_max.
- `n = max(200, n_power)`, rounded up to a multiple of 100, and capped at 500 (1,000 seeds with the void rerun).
- Any n above 200 needs the user's confirmation before the thresholds file is committed, since it uses more of the budget.
- If `n_power` exceeds the cap, the user decides before the thresholds file. Either A-NULL runs at the cap and is reported as underpowered, with its achieved half-width, or the decision changes.
- n is recorded in `decisions.md`.
- INV-SKEW and INV-BASE are expected to be large effects.

**Reading rules for a failed gated item.**
- **INV-SKEW fails:** a bug hunt before anything is read as a finding. A failure with no defect found is reported as found.
- **INV-BASE fails** while INV-SKEW passes: reported as found, with volume share and the limit share.
- **A-NULL fails:** reported with the floor-binding share and `f_high`. If `f_high` = 8, the bound is 0.0625 ticks, and a failure there may still mean an inert floor; the 4c header review decides what follows.

**Void and replication.** The rules are carried over from 4a's thresholds file. In a void path, the measurement and shadow-quote tools rerun on the same seeds at the fixed build, and the parameters are re-derived by the same rules and recorded before the void rerun.

### 7. Header and config changes (public; reviewed with this ADR)

- `core/include/equilibrium/agent.hpp`: `BookView::preArrivalReferences()`, and the constructor overload.
- `core/include/equilibrium/step_sink.hpp`: `StepSnapshot::pre_arrival_ref`.
- New headers:
  - `core/include/equilibrium/dealer/`: `quote_params.hpp`, `quote_policy.hpp`, `quote_builder.hpp`, and `estimators.hpp` (`VolatilityEstimator`, `AdverseSelectionEstimator`, `OrderFlowImbalance`);
  - `agents/competitive_dealer.hpp`.
- `config.hpp`: `CompetitiveDealerConfig` and the seat type `competitive_dealer`. Fields and ranges:

  | Field | Range |
  |---|---|
  | `quote_qty` | [1, kMaxOrderQty] |
  | `placement` | {improve, join, behind} |
  | `skew_multiplier` | [0, 100] |
  | `floor_multiplier` | [0, 100] |
  | `gamma` | [0, 1e6] |
  | `beta_ticks` | [-1e4, 1e4] |
  | `horizon_steps` | [1, kMaxLagSteps] |
  | `ofi_window_steps` | [1, kMaxLagSteps] |
  | `sigma_prior_ticks` | (0, 1e4] |
  | `sigma_half_life_steps` | [1, 1e6] |
  | `a_prior_ticks` | [-1e4, 1e4] (the raw measured mean; the EWMA starts from it and `a = max(0, EWMA)` is applied after) |
  | `a_volume_memory_shares` | [1, 1e9] |
  | `default_markup_ticks` | [0, 1e4] |
  | `inventory_limit_shares` | [1, 1e9] |

- `io`: the JSON keys above, range-checked as for the other seats.
- The runner: the `pre_arrival_ref` column, and the measurement and shadow-quote tools of section 4.
- **Dealer diagnostics export, with no core header change.** The runner's `SeatFactory` keeps non-owning pointers to the `CompetitiveDealer` seats it creates. After the run it reads a public `diagnostics()` accessor in `competitive_dealer.hpp`, and writes it to `run_meta.json` under `dealers`, one object per dealer seat.
  - The pointers are valid only while that seed's engine exists, so the diagnostics are read once per seed, before the engine is destroyed.
  - The keys: `raw_markout_mean_after_burnin`, `floor_violations`, `floor_binding_share`, `fallback_share`, `limit_binding_share`, `fractional_shift_share`, `small_rival_share`, `sigma_mean`, and the quantiles of `kappa` and `|shift|`.
  - The object is written only for dealer seats.
  - *Rejected:* a new virtual on `Agent`, which would change a header every agent sees for one agent's data.
- No floating-point price in the book. A double becomes a price only through the finite-checked floor (bids) or ceil (asks) in `QuoteBuilder` (ADR-001).
- The dealer uses no RNG, so no stream is added (ADR-004).

### 8. Seeds (ADR-006 note of 2026-11-26)

| Use | Seeds |
|---|---|
| Parameter measurement and power (B10, B10-off) | 1,000-1,199 |
| Shadow-quote distinctness check | 1,200-1,299 |
| LOOK replication, only if triggered, in a mode that computes LOOK only | 1,300-1,399 |
| Plumbing and timing (no gated statistic) | 1,900-1,999 |
| Gate attempt 1 | 51,000 to 51,000 + n - 1 (n = 200 unless the power rule of section 6 gives more, at most 500) |
| Void rerun, only after a recorded fix | the next n seeds |

- If the void rerun block is not used, the thresholds file releases it.
- Not touched: the test seeds and 50,500-50,999.
- **Guards:** one shared seed-range module.
  - Configs that contain a `competitive_dealer` seat are refused on every seed in 1-49,999 except the two carve-outs below. On reserved seeds they are accepted only in gate mode, for the attempt and void blocks the thresholds file names.
  - On 1,300-1,399 they are accepted only in a LOOK-replication mode that requires the recorded trigger (the attempt report's flag) and computes LOOK only.
  - On 1,900-1,999 they run only in a plumbing mode that computes no statistic.
  - Exploration modes cannot compute any dealer PnL, edge or markout.
  - Tests check that the guard accepts replication mode, and refuses every other mode, on 1,300-1,399, and that exploration computes no dealer statistic.

**Order of steps.**
1. Measurement (1,000-1,199).
2. Distinctness, which gives `f_high` (1,200-1,299).
3. n_power from the B10-off sd.
4. The user's confirmation, if n > 200.
5. The thresholds file, committed alone.
6. Predictions in `decisions.md`.
7. REPRO.
8. The attempt.

### 9. Tests (written first, seen to fail)

**The spec's list:**

- `r` falls as `q` rises.
- No quote is tighter than the floor.
- Improve, join and behind land on the right tick on both sides, with an integer and with a fractional shift.
- The no-rival fallback, on each side and on both.
- The fallback chain for `m0`, including the previous `m0` not `m`.
- Quotes never cross, including the post-only bound.
- Each estimator matches a hand-computed case, including empty windows and the priors.

**Added:**

- `pre_arrival_ref[t]` equals the reference between the maker and arrival phases, and every agent sees the same span whatever its shuffle position.
- The inventory limit suppresses a side at the bound, and reduces the size when 0 < room < `quote_qty`.
- Cancel and repost every step.
- NaN and huge values in the price conversion.
- The order-grouping property of the `a` estimator.
- A markout observation enters at step t+h+1.
- The quote is a pure function of state and view.
- The OFI window excludes step t.
- REPRO, before the attempt: configs `configs/phase3_f.json`, `configs/phase4a/T.json` and `configs/phase4a/TC_10.json`, seeds 1-10, `--log full`, against faba345. Every pre-existing file, including `summary.csv`, is byte-identical, and so is every pre-existing `market.csv` column. `run_meta.json` is compared key by key, excluding `git_commit`. The `dealers` object appears only in configs with a dealer seat.

### 10. Carried forward from Phase 4a

- **(i)** Compare against B10, with B12 as a sensitivity row. The field is not an equilibrium, and every result says so.
- **(ii)** The re-tune of the focal baseline on `u` is a Phase 4c step.
- **(iii)** The dealer's `a` is a market-wide average over all aggressor volume. It is not conditioned on the depth the dealer quotes at, while selection rises with depth. This limitation is stated with every result, and D's own m_0 is reported against the market `a`.
- **(iv)** The dealer's `a` comes from reference moves and is expected to understate the V-based adverse part. It is reported, not corrected, in 4b. Whether 4c needs a corrected floor is decided at the 4c header review.
- **(v)** 10,000 steps. POP-D re-checks ANCHOR and CAPSHARE because D quotes narrower than the field.
- **(vi)** The censoring at 20 is a 4c matter (check 6).
- **(vii)** The no-rival fallback is exercised, and its share is reported.

### 11. ADR-007 amendments (with this ADR's acceptance)

- Open items 1 and 2 are settled by sections 2 and 3.
- `ref(t)` is `pre_arrival_ref[t]`.
- The fallback chain uses the previous `m0`.
- The floor is `w = max(f * a, 0.5)`, and `kappa = s * gamma * sigma^2 * h`.
- The `2a` benchmark of 4c checks 5 and 6 is the adverse component of ADR-009 section 6, against V.

## Consequences

- The dealer skews whether or not the floor binds, so INV-SKEW tests Ho-Stoll directly.
- Every parameter comes from a rule, or from a market measurement made without the dealer. The 4c grid's floor values are chosen from shadow quotes, never from payoff.
- The floor is known to be biased low against V and not conditioned on depth. 4b reports how large the bias is, and does not fix it after seeing a result.
- With a fractional shift, the "join" quote is one tick wider than the rivals. That is the price of strict ADR-001 rounding, and it is stated.

## Alternatives considered

- **Each maker's own-act reference:** rejected (section 1).
- **A per-agent series of `bestExcluding(self)` before arrivals:** recorded as an alternative (section 1).
- **ADR-007's two compositions, and an integer-rounded shift:** rejected (section 2).
- **A minimum rival size:** rejected (section 3).
- **Tuning `gamma`, `beta` or the markup on the dealer's PnL:** that is tuning to win, which hard rule 7 forbids.
- **Gating only INV-BASE:** it cannot tell skew apart from lower volume (section 5).
- **A relative bound for A-NULL:** it would be unstable when D's `a` is small, and it would be chosen after the scale of `a` is known (section 6).
- **D-off with the informed seats removed:** that moves seat indices and arrival slots, so D-off would no longer be paired with D (section 5).
- **A V-corrected floor in 4b:** it would need V, which only the informed trader may see (ADR-003).

*Amended by ADR-011 (Phase 4c): the grid of s4 is f in {0, 1}, and its distinctness is re-checked on seeds 1,400-1,499.*

*Note, 2026-12-23 (ADR-011 s1, s3): the known feedback of section 1 has no bound in a market without fixed-spread makers, where the price can run away. Phase 4c's dealers use a sigma half-life of 1e6 steps instead of the 100 of section 4. Phase 4b's configs and results do not change: none of its recorded D or D0 runs left 181 ticks of V.*
