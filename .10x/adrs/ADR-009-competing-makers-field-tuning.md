# ADR-009: Competing fixed-spread makers, the tuned field, and markout

**Status:** Accepted (Phase 4a, 2026-11-26). Revision 2 after advisor pre-phase review (Opus;
CHANGES REQUIRED, 6 blocking, 10 non-blocking, all applied); revision 3 after re-review (APPROVE,
non-blocking notes applied); revision 4 after the thresholds-file review (review 3: the runner
writes `summary.csv` in both log modes; the replication rule; ST1-T, ST2-T). Record
`.10x/reviews/phase-4a-advisor-reviews.md`. Sections 2 and 11
approved by the user 2026-11-26 (spec 4.11 amended; ADR-006 note added).
**Date:** 2026-11-26
**Spec:** sections 4.6, 4.10, 4.11, 6, 7 (Phase 4a); ADR-003, ADR-004, ADR-005, ADR-006, ADR-007

## Context

Phase 4a adds competition: several `FixedSpreadMaker` seats at different widths. The spec asks for
tests that two makers at one price share the front of the queue and that conservation holds with
many seats; a sanity result (the tightest maker gets the most fills and the worst post-trade
markout, and results do not depend on seat index); and tuned field widths, chosen on training seeds,
that Phase 4b's adaptive maker will face.

Already in place, so not rebuilt: the engine runs any number of maker seats and reshuffles them every
step from the MakerOrder stream (ADR-003; act order tested in `tests/core/test_engine.cpp`).
`summary.csv` has one row per account per seed, including `mean_sq_inventory`. `trades.csv` has
`step,seq,price,qty,aggressor,resting_agent,incoming_agent`, and `market.csv` has V at the end of
each step; `market.step()` runs first in a step, so every fill in step t sees V_t.

Phase 3 hands over (handoff 2026-11-26): population F (`configs/phase3_f.json`, path-B b01), which
fails ST3-F (pooled 0.9812) and is anchored only to 10,000 steps with three informed seats; a
half-spread-2 maker that loses 4.4 ticks per share in F, so an untuned field proves nothing; and the
next reserved block, 50,300.

Two facts about V used below. With `drift_per_step = 0` (F), `V_{t+1} = V_t exp(-sigma^2/2 + sigma
z)` (`core/src/market.cpp`), so V is a martingale, and no agent sees anything later than V_t at
step t. Hence (i) for any fill at step t, E[s (V_{t+h} - V_t) | fill] = 0 for every h; and (ii) a
seat's terminal PnL splits exactly as `pnl_fund_T = E + H`, with the **edge** `E = sum over its
fills of s q (V_t - p)` and the **inventory term** `H = sum_t q_{t-1} (V_t - V_{t-1})`, where
E[H] = 0 because q_{t-1} is fixed before V_t is drawn. (s = +1 if the seat bought, -1 if it sold;
q in shares; p the fill price.)

## Decision

### 1. No change to a core or io public header

Nothing in `core/include` or `io/include` changes. Two runner-side additions (`apps/runner`, not a
public header, but reviewed as one here):

- `EdgeAccumulator`, a `StepSink` next to `SummaryAccumulator`, computing per account the edge E
  (from each step's `trade_records` and `fundamental`) and the inventory term H (from `agents`
  inventories and successive fundamentals). `summary.csv` gains two columns at the end,
  `edge_fund` and `inventory_fund`. Tested against hand-computed cases and against the identity
  `edge_fund + inventory_fund = final_pnl_fund` within `1e-6 * max(1, |final_cash| + |q_T V_T| +
  |E| + |H|)` (a scale that does not break when PnL is near 0 while E and H are large), and the sums
  of `edge_fund` and of `inventory_fund` over all accounts are each 0 (conservation). Signs per trade:
  the incoming account has s = +1 if the aggressor is Buy, the resting account s = -1. The engine
  takes one `StepSink*`, so the runner composes the two accumulators; a halted run
  (`ledger_overflow`) is excluded by its `status`.
- The runner writes `summary.csv` in both log modes (revision 4): in `--log full` a composite sink
  (`CsvFullSink` + `SummaryAccumulator` + `EdgeAccumulator`) writes it beside the per-step files, so
  the runner's `edge_fund` exists for every run and the runner-vs-Python tie of section 6 can run.
  Every E used by a gate statistic is the runner's `edge_fund`.
- Nothing else. Markout at every horizon is computed in Python from full logs.

If 4b or 4c needs the edge inside the core (e.g. for learning payoffs), it moves into
`AgentSummary` then, through a reviewed header change.

### 2. `--seats`: not built; spec 4.11 amended (needs the user's approval)

Every Phase 4a config is produced by one tested Python function from one base config (population F)
plus a list of maker widths, in canonical form; gate configs are committed before the attempt.
`run_meta.json` already records the hash of the parsed config and the seat assignment. A `--seats`
flag would be a second way to state the seat list, with its own parser, validation and hash rules,
and would still have to repeat the trader seats. The paired seat swap (ADR-006) is a property of two
configs that differ in one seat. Tests: the generator's swap configs differ in exactly one seat, and
the analysis checks that from `run_meta.json`.

Alternative held in reserve: `--seats <path>`, a JSON file `{"seats": [...]}` replacing
`config.seats` before `validate()`, hash taken after. Built only if the user prefers it.

### 3. Seat layout: traders first, then makers

Every Phase 4a config lists F's trader seats first, in F's order (informed lag 0, 5, 20,
institutional), then the N maker seats. F's trader parameters are copied unchanged.

Reason: per-seat streams are keyed by seat index (ADR-004). Within one N any fixed layout is paired
by seed; traders-first also keeps the institutional seat at index 3 for every N, so the institutional
coins are the same across N (no comparison across N is paired anyway, since the MakerOrder shuffle
length is N). Consequence, stated: F had its maker at seat 0 and its institutional trader at seat 4,
so no 4a run reproduces a Phase 3 F run seed for seed. **REPRO:** `configs/phase3_f.json` on seeds
1-10 gives byte-identical `market.csv`, `agents.csv` and `trades.csv` at 3120adb and at the
attempt build; any difference is explained in `decisions.md` before the attempt.

### 4. The tuned field: the minimum-epsilon symmetric equilibrium in widths

Neither the spec nor ADR-006 defines "tuned widths" for a field of several makers. Decision: N = 4
fixed-spread makers each pick a half-spread from a grid; the tuned field is the symmetric profile
with the smallest best-deviation gain on the grid.

- **Grid** W = {1, 2, 3, 4, 5, 6, 8, 10, 12, 16, 20} ticks; `quote_qty = 10` for every maker (F's
  maker value), never varied. w = 1 is the smallest valid width (`validate`), a feasibility corner,
  not a grid artefact.
- **Payoff** of a seat: `u = pnl_fund_T - eta * mean(q^2)` (ADR-005) at **eta = 0**. Reason: eta
  depends on `lambda`, which ADR-005 fixes in the 4c config before any learning run; choosing it
  in 4a to tune the field would choose it for a purpose it was not meant to serve. Every result is
  reported at eta = 0 anyway (ADR-005).
- **Estimator:** the seat's edge E, not `pnl_fund_T`. By the martingale fact above, E[E] = E[u at
  eta = 0], so it is an unbiased estimate of the same quantity, without H, which for a maker with no
  inventory control carries most of the variance and does not cancel in a paired difference (the
  deviator's inventory path differs between the two configs). `pnl_fund_T` is reported alongside.
- **Deviation matrix:** for every (w', w) in W x W, the config with the first maker seat at w' and
  the other three at w, run on the tuning seeds with `--log summary`. `ebar(w', w)` = mean over
  seeds of the first maker seat's E. The deviator sits in the same seat in (w', w) and (w, w), and
  with N fixed the MakerOrder shuffle gives that seat the same act-position sequence in both, so the
  pairing is tight. Using the first seat of (w, w) as the baseline, not the four-seat average, is
  deliberate for that reason; its validity rests on exchangeability of seats, which gate item SEAT
  tests.
- **Rule, fixed now:** `g(w) = max over w' of ebar(w', w) - ebar(w, w)` (>= 0, since w' = w gives
  0). `w* = argmin over w of g(w)`; exact ties can occur only at g = 0, and go to the smaller w,
  the most competitive equilibrium and so the hardest field for 4b. w* is the symmetric
  epsilon-Nash with the smallest epsilon on the grid. With `quote_qty` acting as a capacity this is
  a Bertrand-Edgeworth game, which may have no pure equilibrium, so g(w*) > 0 is a possible, honest
  outcome.
- **Reported:** the full matrix with paired CIs; g(w) for every w; the best-response map; the set of
  widths *not rejected* as equilibria (no deviation whose Bonferroni-adjusted CI, over the 10
  deviations, lies above 0), because a maximum of 10 noisy differences is biased upward, and more in
  noisier columns (the family is the number of deviations: 10 on the base grid, 13 after an
  extension); `ebar(w*, w*)` and the mean `pnl_fund_T` at (w*, w*) with CIs (negative means
  the equilibrium field loses money); and the collusive benchmark, the diagonal maximum
  `argmax_w ebar(w, w)`.
- **Edge rule:** if w* or any best response to w* is 20, the full matrix is rerun on the grid
  extended by {24, 32, 48} (14 x 14), on the same seeds, once, and reported. If w* or a best response
  to w* is then 48, Phase 4a stops and the result goes to the user: it would mean fixed-spread market
  making in F pays at no width on the grid. That is a finding, not a reason to change F.
- **Report only:** N = 1, the single-maker profile at each w in W (11 configs, same seeds): the best
  single width, context for the inherited -4.4 ticks per share. The N = 2 matrix is not run in 4a; it
  belongs to 4c's check 5.
- **Out of sample:** the deviation row `ebar(w', w*)` for every w' is rerun on the reserved block
  (TUNE-CONF), so the selection optimism of the argmin is measured.

Alternatives considered: one common width maximising joint profit (collusive, not competitive; it is
reported as the benchmark); best-response iteration from w = 2 (can cycle, path-dependent; the
matrix finds the same fixed point when one exists); a different width per seat (no rule picks them);
tuning on `pnl_fund_T` (same mean, far more variance).

### 5. The heterogeneous field H

T is symmetric, so it has no "tightest maker". The winner's-curse checks use a second field, fixed
now and never tuned: **H = four makers at half-spreads 1, 2, 4, 8**, in that seat order after the
traders. H is also run in its four cyclic rotations of the maker seats (H, H-r1, H-r2, H-r3), each
width in every maker position, for the seat-position report.

### 6. Markout and the edge decomposition

For a maker fill of q shares at price p in step t, side s:

- **Markout per share at horizon h**, price-inclusive, against V: `m_h = s (V_{t+h} - p)`. By the
  martingale fact, E[m_h] = E[m_0] for every h; h = 0 has the least variance. **The gate uses
  m_0 = s (V_t - p)**, the per-share edge. A maker's markout is the qty-weighted ratio of sums over
  its fills, pooled over seeds; fills with t + h > T are dropped and counted.
- **Look-ahead check:** the post-fill move has mean exactly 0 for every maker and h. The tested
  statistic is the per-seed total `sum over fills of s q (V_{t+h} - V_t)` and the CI of its mean
  across seeds (expectation exactly 0; a qty-weighted ratio would carry an O(1/n) bias). Reported per
  maker at h = 1, 10, 50, 100; at h = 10 it is an integrity item (section 10). A real failure means
  something sees the future.
- **Practitioner's markout:** against the reference price at h = 10, `s (ref_{t+10} - p)`,
  reported only. Here h matters, because the reference converges to V.
- **Decomposition with content:** `s (V_t - p) = s (c_t - p) + s (V_t - c_t)`, the spread captured
  against a pre-trade reference `c_t`, plus the adverse-selection component. The reference at the
  start of the arrival phase is not logged (the same gap as ADR-007's `ref(t)`), so `c_t` is the
  reference price at the end of step t - 1 from `market.csv`, an approximation, stated as such.
  This is the definition of the adverse component that ADR-007's `2a` benchmark (4c, checks 5 and 6)
  uses; ADR-007 gets the matching cross-reference at the 4b header review.
- **Accounting tie:** for every maker and seed, `sum over its fills of q s (V_T - p)` equals
  `final_pnl_fund` and E + H = `final_pnl_fund`, and the runner's `edge_fund` equals the Python E from full logs,
  each within the tolerance of section 1.
- **What the spec's prediction faces, stated now.** An informed entry trades at least `entry` ticks
  better than its own signal; an unwind trades up to `exit` through it. For the lag-0 seat, a maker
  filled by an entry loses at least `entry` per share against V whatever its width; for lags 5 and
  20 there is no bound against V_t. A wide maker is reached only by orders that walk through tighter
  quotes: informed IOCs whose limit reaches it (mispricing at least width + entry against the
  centre), or large noise or institutional orders. Its fills are therefore selected on larger
  mispricing, and "the tightest maker has the worst markout" may fail. It is run and reported as
  found.

### 7. Seeds

- Tuning matrix and N = 1 (section 4): exploration seeds 701-900, n = 200, `--log summary`.
- Exploration and analysis checks on real data (H and its rotations, T at w*): 501-600.
- Plumbing and timing only: 901-999.
- Gate attempt 1: reserved 50,300-50,499 (n = 200, two blocks). A voided attempt (section 10)
  reruns on 50,500-50,699 after a recorded fix.
- Test seeds (1,000,000 and up) are not touched.
- A seed-range guard in the analysis code (as Phase 3's `EXPLORE_SEED_RANGE`): the matrix accepts
  701-900 only, exploration 501-600, and both refuse 50,000-50,999 and 1,000,000+.
- Fallback, fixed now: the timing on plumbing seeds projects the whole tuning workload (the 11 x 11
  matrix, the possible 14 x 14 extension, N = 1) at the stated number of parallel runner processes.
  If it exceeds 6 hours of wall time, more processes are used first; only if that is not enough is
  the tuning sample 701-800 (n = 100), and then 801-900 stay unused by any 4a statistic.
- After 4a the 1-999 exploration pool is used up except 901-999. Later phases' tuning and
  exploration use 1,000-49,999 (ADR-006 note, section 11).

### 8. Horizon and population

`steps = 10,000`, the only horizon at which F is known to be anchored. F's trader parameters are
frozen: Phase 4a never changes an informed or institutional value. Adding makers changes the
population, so anchoring, cap share and the two-sided share are re-checked in T on the reserved
block (POP-T), with Phase 3's definitions.

Stated now (advisor, answering whether T can decouple without POP-T noticing): four makers centring
on each other rebuild a wall of 40 shares a side at a common centre every step; any common centre is
a neutral fixed point, and with p = 0.5 the three informed seats take at most 30 of it per step. The
price may then move less per unit of informed flow, so |ref - V| can be larger but stationary, which
ANCHOR's late-over-early ratio passes, and informed inventories can drift. So the level is reported
against a one-maker baseline (section 10), with the direction expected now: |ref - V| in T at least
as large as in F1, most strongly if w* is 1 or 2.

### 9. Tests

- **Queue front:** two real `FixedSpreadMaker` seats at the same width. They do not always quote the
  same prices (each centres on the other's latest quotes), so each statistic is conditioned, with a
  minimum qualifying count stated in the test so it cannot pass vacuously, and a binomial band stated
  in the test. (a) Priority: with no arrivals (`arrival_rate = 0`) the end-of-step book is the
  after-maker book, read through `engine.book()`; on steps where both rest at the same best price,
  the share in which each maker's order is first in time priority. (b) Fills: a separate config with
  noise `p_market = 1` and `quote_qty` well above the noise size (lognormal mean about 11 shares), so
  the makers are usually the only resting liquidity and a market order often fills exactly one of
  them; conditioned on such fills at a shared price, each maker's share, from the trade records.
- **Many seats:** 16 maker seats at mixed widths plus F's traders: engine invariants every step,
  `maker_marketable = 0`, `rejected_orders = 0`, `rejected_cancels = 0`. This debug-build test is the
  only check of the book's internal invariants (level totals, zero-remaining orders, ownership
  tables) with many makers; release gate runs check conservation and an uncrossed book from outputs.
- **EdgeAccumulator:** hand-computed cases; the E + H identity on a full simulation; runner
  `summary.csv` columns.
- **Config generator (Python):** trader seats byte-identical to F's and first; makers with the
  requested widths in order; swap configs differ in exactly one seat; output validates through the
  runner.
- **Markout and edge (Python):** hand-computed m_h, the decomposition, censoring at T, the pooled
  ratio inside a bootstrap resample, a maker with zero volume in a resample.
- **Phase 3 definitions generalised (Python):** `phase3_sanity.py` assumes one maker at seat 0
  (and `phase2_sanity.maker_agent` likewise). The 4a code reads roles from `run_meta.json`; a
  regression test reproduces the Phase 3 attempt values (ANCHOR-F, INF-PX, cap share, MK2-F) from
  the Phase 3 F data.

### 10. Gate and reading rules (thresholds and bands in `.10x/sanity/phase-4a-thresholds.md`, committed alone before any run)

Gate configs on the reserved block: T (traders + four makers at w*), `--log full`; H and its three
rotations, `--log full`; F1 (traders + one maker at w = 2, the traders-first layout) and F1* (traders + one maker at
w*), `--log full`; the TUNE-CONF row (deviator at each w' != w* against three at w*), `--log summary`.
Release builds do not run the engine's invariant assert, so integrity is measured from outputs:
conservation from `agents.csv`, an uncrossed book from `market.csv`, `rejected_*` and
`maker_marketable` from `run_meta.json`.

- **Integrity** (every gate config, every seed): conservation, uncrossed book, `maker_marketable`,
  `rejected_orders`, `rejected_cancels` all 0; INF-PX 0 violations; the accounting ties of
  section 6; the look-ahead check (per maker in T and H, post-fill move at h = 10, Bonferroni CI
  contains 0). MK2 per maker is reported, not gated: in a multi-maker field it is a heuristic bound,
  not an identity (it needs the inventory part not to be positive), and the accounting ties are the
  real check.
- **WC-FILLS** (H, per seed averaged over its four rotations, which balances maker position and uses
  all the reserved H data): the half-spread-1 maker has more fills, and more shares traded, than each
  other maker (per-seed paired differences, CIs above 0, Bonferroni over the three comparisons).
- **WC-MARKOUT** (H, pooled over the four rotations): its pooled m_0 is lower than each other maker's
  (three differences, CIs below 0, Bonferroni, ratios recomputed inside each resample).
- **SEAT** (T, exchangeable by construction): each maker seat's share of the four makers' volume,
  per seed, and its edge per share; paired within-seed contrasts; every seat's Bonferroni-adjusted
  CI for volume share inside 0.25 +/- delta, delta and its a-priori reason fixed in the thresholds
  file; edge per share by seat is reported, not gated. The achieved half-width is reported as the
  smallest detectable seat effect. Two failure modes are read differently: a CI that excludes 0.25
  points to an engine bug (seats are exchangeable by construction) and is handled like the
  look-ahead rule below; a CI that contains 0.25 but reaches past +/- delta is inconclusive
  (underpowered), not evidence of a seat effect. H's rotations are reported by maker position, not
  gated. The evidence that seat index carries no
  advantage remains the shuffle tests and the queue-front test; SEAT is their statistical check.
- **TUNE-CONF** (reserved, field w*): no w' has a paired difference `ebar(w', w*) - ebar(w*, w*)`
  whose Bonferroni-adjusted CI (over the deviations) lies above 0.
- **POP-T** (T): ANCHOR, cap share and ST3 with Phase 3's definitions and thresholds, plus ST1-T and
  ST2-T with Phase 2's (revision 4: stationarity with four makers is not inherited from F). Expected,
  stated now: ST3-T passes (four makers repost 40 shares a side every step, and an informed IOC at
  p = 0.5 never empties a side); not guaranteed (an institutional child, 50 shares plus any rolled-over
  remainder, at offset 10 can clear a side).
- **Reported only:** mean |ref - V|, quiet and stressed, in T against F1* (paired by seed; the
  number-of-makers contrast at equal width, the mechanism of section 8) and against F1 (continuity
  with Phase 3); F1's values next to Phase 3's DX-3 (6.71 / 33.75 ticks), expected to agree
  statistically, not seed for seed, as a check on the new layout; informed
  |inventory| / cap in windows A and B in T; the N = 1 profile; markouts at other horizons and
  against the reference; MK1 and MK2 per maker; spread, depth and trades per step in T.

**Reading rules, fixed now:**

- **Void:** a failed integrity item other than the look-ahead check voids the attempt: the cause is
  found and fixed, recorded in `decisions.md`, and the attempt reruns on 50,500-50,699. A failed
  look-ahead check (a 5% family-wise false-alarm rate by design) or a SEAT CI that excludes 0.25 is
  handled mechanically: the same statistic for the same unit is recomputed on the 501-600
  exploration runs (95% CI, no Bonferroni); if it replicates there on the same side the attempt is
  void (and if no code defect is then found, the void-rerun block is not used and 4a goes to the
  user); a cause voids it only if it is a code defect shown by a test that fails before the fix and
  passes after; otherwise it is recorded as a false alarm and the results stand. Exact text in the
  thresholds file, which also fixes the void path (tuning and exploration rerun at the fixed build;
  a second void stops 4a and goes to the user).
- **Everything else is reported as found.** No re-tuning of widths, of H or of F after the reserved
  block is seen, and no attempt 2 (Phase 3's precedent).
- **TUNE-CONF fails:** 4b still uses w*, with the out-of-sample g(w*) and the not-rejected set
  reported beside it.
- **POP-T fails:** reported as found; an ANCHOR-T failure goes to the user before 4b starts, because
  an unanchored price undermines the adverse-selection reading of every later result.
- **WC-FILLS or WC-MARKOUT fails:** reported as found, with the edge decomposition by maker as the
  explanation offered, not as a pass.

### 11. ADR-006 note (needs the user's approval)

A dated note is added to ADR-006 recording: the fixed field is the minimum-epsilon symmetric width
at N = 4, eta = 0, in population F only (this ADR); 4b's focal fixed-spread baseline is the eta = 0
best response to that field on the grid, labelled as such; once 4c fixes `lambda`, the focal
baseline is re-tuned on u at eta(lambda) by recomputation from the 4a column data (seeds 701-900,
using `mean_sq_inventory`), with no new seeds; the fixed field is tuned at eta = 0 while the
learned field learns at eta(lambda), and that asymmetry is stated with every result; later phases'
tuning and exploration use seeds 1,000-49,999.

## Consequences

- 4b's fixed field is three makers at w*; its focal baseline is the eta = 0 best response (w* itself
  when g(w*) = 0).
- The field is tuned in population F only. ADR-006 asks for an informed-heavy and an informed-light
  regime, and no informed-light population exists yet: P-on (one informed seat) is not anchored
  (Phase 3, DX-1). Defining it is left open, to be settled before Phase 6's first test run.
- `summary.csv` gains two columns at the end; Python readers are updated in the same commit.
- No core header changes, so the browser build and the CRN tests are untouched.
- Still open, not addressed in 4a: the cause of the positive corr(q_{t-1}, dref_t) in config M.

## Alternatives considered

Listed under each decision above.

*Amended by ADR-011 (Phase 4c): the edge of s1 is computed in the core (`SummaryAccumulator`), with the same summation order; `summary.csv` is unchanged.*
