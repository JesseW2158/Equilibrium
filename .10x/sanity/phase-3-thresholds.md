# Phase 3 sanity checks: definitions and thresholds

**Status:** fixed 2026-11-25, revised 2026-11-26 before any reserved run (revision note at the end), after the advisor review (Opus; CHANGES REQUIRED, 5 blocking, all
applied; record `.10x/reviews/phase-3-advisor-reviews.md`). The user approved narrowing MK1b/MK3
gating to config M and gating ANCHOR-F (2026-11-25, decisions.md). Committed on its own before any
exploration or run on a reserved block. Never edited after a run on a reserved block; a failure is
reported as it is (hard rules 6 and 7).
**Spec:** section 7, Phase 3: "Sanity: one fixed-spread maker against one informed trader, no
noise, loses money with CI excluding zero. This isolates adverse selection before competition is
added. `|mid - V|` is smaller with informed traders on than off." Section 8 risk register: "Price
detaches from fundamental ... tracking-error check in Phase 3". ADR-003, ADR-006.

## Seeds and attempts

- **Reserved:** attempt k uses the next free block of the reserved range 50,000-50,999 (ADR-006
  note). Phase 2 used 50,000-50,099, so attempt 1 is 50,100-50,299, n = 200 (revised before any
  reserved run, see the revision note at the end). All five configs run
  on the same block in one attempt. A failed attempt sends the next one to the next block. The range
  leaves 9 blocks for every remaining phase, so a failed attempt costs a block later phases need.
- **Exploration** (choosing the informed and institutional defaults, and re-tuning after a failed
  attempt) uses seeds 401-999 only (1-400 are used; 401-500 were the unused ST1-LH extension).
  Procedure below.
- Every attempt is recorded in `decisions.md` with config hashes, commit and result.

## Setup, fixed in advance

All configs are committed in canonical form before the attempt. Market and noise at the
`config.hpp` defaults (lifetime 30). Maker seat as in Phase 2: `fixed_spread_maker`,
`half_spread_ticks = 2`, `quote_qty = 10`, fixed now and never varied in exploration.
`steps = 10,000`, `--log full`, burn-in steps 1-1,000 excluded where a window is used.

| Config | Noise | Seats, in seat order |
|---|---|---|
| **A** (adverse selection) | off (`arrival_rate = 0`) | maker; informed (lag 0) |
| **P-on** | on | maker; informed (lag 0) |
| **P-off** | on | maker; informed (lag 0) with `entry_threshold_ticks = 10,000` (never triggers; same slot list as P-on) |
| **F** (Phase 3 population) | on | maker; informed lag 0; informed lag 5; informed lag 20; institutional |
| **M** (regression) | on | maker (Phase 2 config M, unchanged) |

All informed seats share one parameter set; only `lag_steps` differs (and P-off's entry). The
other informed and institutional parameters are the `config.hpp` defaults when the configs are
committed. P-on and P-off differ only in that one value, so the ArrivalOrder permutation, V and the
noise intents are identical per seed.

Why lags 0, 5, 20: in the quiet regime V moves about `2 x sqrt(k)` ticks over k steps
(`sigma_quiet x V_0` = 2 ticks per step), so lag 5 (about 4.5 ticks) is near the entry threshold
and lag 20 (about 9 ticks) well beyond it.

Bootstrap: percentile, 10,000 resamples of seed indices, seed 20261113 (ADR-006). Ratios of means
are recomputed inside each resample.

**REPRO, before attempt 1:** config M on seeds 1-10 gives byte-identical `market.csv` and
`agents.csv` from the Phase 2 merge (4f01469) and from the attempt build; any difference is
explained and recorded in `decisions.md` before the attempt.

## Checks

### Run integrity

| Id | Statistic | Pass if |
|---|---|---|
| CONS | as Phase 2, from `agents.csv` | every step of every seed, every config |
| MK4 | as Phase 2 | every seed, every config |
| CAP | every informed seat's `|inventory|` <= its `inventory_cap` at every step, from `agents.csv` | every step of every seed, every config with an informed seat |
| INF-PX | Every trade whose incoming agent is an informed seat with lag k, with `s = V_{max(0, t-k)}` read from `market.csv` (`V_0 = opening_price_ticks`): a buy has `price <= s + exit_threshold_ticks`, a sell `price >= s - exit_threshold_ticks`, compared in double with no tolerance (V is logged round-trip exact by `std::to_chars`). No informed seat is ever the resting agent of a trade. | every trade of every seed, every config with an informed seat |
| ACT-A0 | A: fills of the noise account (AgentId 0) | 0 in every seed; else P1 is unevaluable and fails |
| ACT-OFF | P-off: fills of the informed seat | 0 in every seed; else P2 is unevaluable and fails |
| PAR | F, every closed parent: filled + `unfilledQty()` = `parent_qty`; filled equals the institutional seat's traded quantity over the parent's steps from the trade log; start steps follow `a_0 = gap_steps + 1`, `a_{p+1} = a_p + duration_steps + gap_steps` | every parent of every seed |

### Adverse selection (config A)

| Id | Statistic | Pass if |
|---|---|---|
| P1 | maker terminal `pnl_fund` | 95% CI of the mean strictly below 0 |
| ACT-A | informed fills per seed | every seed >= 1 fill; else P1 is unevaluable and fails |

P1 is expected to be strongly negative by construction: the maker is the only liquidity, and an
informed trader with lag 0 trades with it only when its quote is at least `entry` ticks the wrong
side of V. A large negative value is the intended effect; INF-PX, not the size of P1, is what rules
out a leak.

Reported in A: maker terminal `pnl_mid` (mean, CI); informed terminal `pnl_fund`. Mechanism,
per seed: `E = sum over maker fills of signed_qty x (V_t - price)` and `H = sum over t = 1..T of
q_{t-1} x (V_t - V_{t-1})` (`q_0 = 0`), with `E + H = pnl_fund_T` checked to a tolerance fixed in
the analysis code before the run. Expected, stated now: `E / maker volume <= -entry_threshold_ticks`
in every seed (every maker fill in A is an informed entry; an unwind cannot fill against a lone maker
whose half-spread 2 exceeds exit 1), and `H` has mean about 0 and carries the variance. Also
reported: the count of informed fills in A with `|price - s| < entry` (expected 0).

### Price discovery (P-on against P-off, paired by seed)

| Id | Statistic | Pass if |
|---|---|---|
| P2 | per seed `d = ln(mean over steps 1,001-10,000 of |ref_t - V_t| in P-on / the same in P-off)`; P2 is the mean of per-seed `d` (no ratio inside the resample) | 95% CI of mean `d` strictly below 0 |

`ref_t` is the end-of-step reference price (the mid when both sides are present). Reported: ST3 in
P-on and P-off; P2 recomputed on the mid over two-sided steps only (the spec's wording); each arm's
mean `|ref - V|` in ticks; share of P-on steps with the informed seat at its cap.

### Anchoring (config F)

| Id | Statistic | Pass if |
|---|---|---|
| ANCHOR-F | per seed `d = ln(mean |ref_t - V_t| over steps 7,001-10,000 / the same over 1,001-4,000)` (Phase 2 windows B and A) | upper end of the 95% CI of mean `d` <= +0.15 |

Rationale, fixed now: a price not anchored to V diffuses relative to it, `E|ref_t - V_t|`
proportional to `sqrt(t)`, which gives `d` = ln(92.0 / 49.2) = +0.63 for these windows; an
anchored price gives `d` about 0. +0.15 is under a quarter of the unanchored value. The same `d` is
reported for P-on and P-off; P-off is expected near +0.6, which tests the rationale itself.

### Maker in the informed configs

MK3 ("no drift with inventory") and MK1b are no-information properties; they gate in config M only
(see the next section; user, 2026-11-25, decisions.md). In configs A, P-on and F, MK1, MK1b, MK3, `S` and `I` are reported only;
`I` is expected, stated now, to be negative (adverse selection).

| Id | Statistic | Pass if |
|---|---|---|
| MK2-A, MK2-P, MK2-F | MK2 (Phase 2 definition, bound `half_spread_ticks + 0.5 = 2.5`) in A, P-on and F | as Phase 2 |

MK2 is an upper bound on per-share income that informed traders can only lower, so a breach means an
accounting or matching bug.

### Phase 2 properties kept (config M, regression)

The Phase 2 gate checks ST1-ST3, ACT, MK1b, MK2 and MK3 rerun on config M with the Phase 2
definitions and bands. They must still pass. MK1 stays reported only (user, 2026-11-25).

### Population (config F)

| Id | Statistic | Pass if |
|---|---|---|
| ST3-F | share of steps 1,001-10,000 with both sides present | pooled >= 0.99, every seed >= 0.95 |
| ST1-F, ST2-F | Phase 2 ST1 and ST2 definitions and bands, on config F | as Phase 2 |

Reported in F: per informed seat, fills, mean |inventory|, share of steps at the cap, terminal
`pnl_fund`; lag ordering: per informed seat `mean(pnl_fund_T) / mean(volume)`, and the paired
differences lag 0 minus lag 5 and lag 0 minus lag 20, ratios recomputed inside each resample
(expected, stated now: both > 0); institutional completed parents and mean quantity shortfall
(`unfilledQty / parent_qty`) over completed parents; maker MK1, MK1b, `I`; mean spread, depth,
trades per step.

Reported in M and in F: per-seed corr(q_{t-1}, Δref_t) and corr(q_{t-2}, Δref_t) (Phase 2 D6).
Expected, stated now: M replicates Phase 2's positive value; F is lower. F's value mixes the two
effects and does not close the Phase 2 open item.

## Exploration (seeds 401-999, config F only)

**Target.** In config F: ST1-F, ST2-F, ST3-F and ANCHOR-F pass; each informed seat averages >= 100
fills per seed and is at its cap in < 50% of steps; the institutional trader's mean quantity
shortfall is < 20%; CONS, MK4, CAP, INF-PX and PAR pass. The maker's parameters, the lags (0, 5,
20) and P-off's entry are fixed now.

**Procedure, fixed now.**
1. The current `config.hpp` defaults are run on seeds 401-500; target items are pooled point
   estimates, per-seed items as stated. If every item holds, the defaults are kept and confirmed on
   501-600.
2. Otherwise a grid over `inventory_cap`, `order_qty`, `entry_threshold_ticks`,
   `exit_threshold_ticks` (and the institutional keys only if the shortfall item fails) is written
   into `decisions.md` before it runs, evaluated on 401-500, and the first point in the written grid
   order that meets every item is taken and confirmed on the next unused 100-seed block; a failed
   confirmation sends a new grid to the next unused block.
3. Market and noise defaults are not varied (a change reopens the Phase 2 gate).
4. The explore mode computes only the target items, CONS, MK4, CAP, INF-PX and PAR; a test enforces
   that it cannot compute a maker number, P1, P2 or any statistic from configs A, P-on or P-off.

## Reading, fixed in advance

- The gate passes if all of these pass: CONS, MK4, CAP, INF-PX (every config); ACT-A, ACT-A0, P1;
  ACT-OFF, P2; MK2 (A, P-on, F); ST1-F, ST2-F, ST3-F, ANCHOR-F; the config M regression.
- A CONS, MK4, CAP, INF-PX, PAR, ACT-OFF or ACT-A0 failure is a bug, not a result: the attempt is
  void (its other numbers are reported, marked void), the bug is fixed and recorded, and the next
  attempt takes the next reserved block.
- Any other failure is reported as found; re-tuning only on 401-999 by the procedure above; the next
  attempt takes the next reserved block. A failure not explained in one pass goes to the advisor.
  Thresholds are never changed.

## Revision note, 2026-11-26 (user decision, before any run on a reserved block)

Exploration on seeds 401-500 found no point meeting every target item in three rounds
(decisions.md 2026-11-25, 2026-11-26; advisor reviews 4 and 5). The user chose a design change
(ADR-008, informed participation limit) and fixed three things before any of its numbers exist:
attempt 1 runs on 50,100-50,299 (n = 200) because of ANCHOR-F's power at n = 100; the path-B
exploration grid runs on seeds 601-700 with confirmation on 701-900 (n = 200); path B is the last
design attempt, after which a failure is reported as found. No threshold, band or statistic changed.

This note overrides "Procedure, fixed now" step 2 and the last bullet of "Reading, fixed in
advance" for Phase 3, as follows (advisor review 6):
- Only the first path-B grid point that meets every item on 601-700 is confirmed (701-900). If its
  confirmation fails, no other point is tried and config F is reported as failing.
- If attempt 1 fails a non-integrity item, it is reported as found: no re-tuning and no attempt 2.
- If attempt 1 is void (a CONS, MK4, CAP, INF-PX, PAR, ACT-OFF or ACT-A0 failure), the bug is fixed
  and recorded and the attempt reruns on 50,300-50,499 (n = 200).
- Seeds 901-999 are not used for any Phase 3 statistic; plumbing and debugging only.
- Stated before the runs: ST3-F's "every seed >= 0.95" is a minimum over 200 seeds in the
  confirmation and the attempt, stricter than at n = 100; selection at n = 100 has less ANCHOR-F
  power than the confirmation, so an anchored point may be skipped (conservative).

Addendum, 2026-11-26 (user decision, before attempt 1): attempt 1 runs although config F failed the
exploration target. The informed and institutional parameters are those of path-B point b01 (first in
the written order meeting every item but ST3-F), set in the committed configs rather than as the
`config.hpp` defaults; ST3-F is declared in advance as expected to fail. Nothing else changes.

- (2026-11-26, final review) The code now enforces the line above: explore mode accepts only seeds 401-900 (`phase3_sanity.py` EXPLORE_SEED_RANGE). Where this file says 401-999 for exploration, read 401-900.
