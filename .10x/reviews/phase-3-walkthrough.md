# Phase 3 walkthrough: informed and institutional traders

**GATE FAIL on ST3-F (pooled 0.9812 < 0.99), declared in advance; every check of the spec's Phase 3 sanity text passes (P1, P2).**

Branch `phase-3-traders`, 18 commits on top of `master` at HEAD ec05bb6 when this was written. Advisor reviews: `.10x/reviews/phase-3-advisor-reviews.md` sections 1-8 (all on Opus: header review, thresholds review, stop-rule reviews, ADR-008, pre-attempt check, exit review). The exit review is section 8: CHANGES REQUIRED, 5 blocking, 5 non-blocking; no leak, accounting bug or undefined behaviour found.

Declaring the failure in advance does not convert it. The gate reads FAIL.

## 0. User exit decisions (2026-11-26, decisions.md)

1. Phase 3 exits with the failed gate item, reported as found. This walkthrough leads with the FAIL.
2. Config F at path-B point b01 (`configs/phase3_f.json`) is the informed and institutional population Phase 4a builds on, with its limitations listed (section 8). Longer runs re-check anchoring. ADR-008 is Accepted.

Earlier user decisions that shaped the phase: ST3-F left unchanged after the step-2 failure (2026-11-25); path B (a participation limit) chosen over a quiet-regime-only ST3-F and over reporting the failure (2026-11-26); then, on resuming, three conditions: attempt 1 at n = 200 on 50,100-50,299, path-B exploration on fresh seeds, and path B is the last design attempt (section 4). The user also ran attempt 1 although config F had failed the exploration target.

## 1. What was built

| Piece | Where | What it does |
|---|---|---|
| `InformedTrader` | `core/src/agents/informed_trader.cpp` | Deterministic, draws nothing. Signal s = its own lagged oracle value; r = `BookView::referencePrice()`. If s - r > entry it sends a buy IOC at floor(s - entry); if r - s > entry a sell IOC at ceil(s + entry); if |s - r| < exit and it holds inventory it unwinds toward zero at no worse than s -/+ exit. Size = min(order_qty, room under the cap or the position); with max_participation p < 1, also min with floor(p x D). Orders outside the valid price range are not sent. |
| `FundamentalOracle`, lagged | `core/include/equilibrium/fundamental_oracle.hpp` | The only read access to V. One oracle per informed seat, lag fixed at construction (0 = current V_t, k = V_max(0, t-k)), stored by value in the trader. The constructor asserts `0 <= lag <= maxLagSteps`. |
| `MarketGenerator` history | `core/include/equilibrium/market.hpp` | A ring buffer of max_lag_steps + 1 values, sized by the engine from the largest informed lag in the config. Memory is bounded however long the run. |
| `InstitutionalTrader` | `core/src/agents/institutional_trader.cpp` | TWAP parent order sliced into IOC children. Parent p occupies steps a_p .. a_p + duration - 1, with a_0 = gap_steps + 1 and a_(p+1) = a_p + duration + gap. One fair coin per parent (buy/sell) at its first step. Child at slice j = floor(parent_qty (j+1)/slices) - filled so far, so an unfilled remainder rolls on. Child is an IOC at floor(r + offset) (buy) or ceil(r - offset) (sell). Remainder at close is abandoned and logged as a shortfall. The parent closes in `drainParentRecords`, not in `act`, because the last slice's fills arrive after `act` returns. |
| Per-seat streams | `core/src/engine.cpp` (`makeSeats`), ADR-004 amendment | The institutional stream is `Rng::forStream(seed, Stream::Institutional, seat index)`. The informed trader gets no Rng. |
| Participation limit | ADR-008; `InformedTraderConfig::max_participation` | Default 1.0 = no limit and a byte-identical bypass (depth is read only when p < 1). |
| Config, validation, JSON | `config.hpp`, `core/src/config.cpp`, `io/src/config_json.cpp` | Range and cross-field rules for both trader types (exit < entry, lag <= run.steps, duration % slices == 0); JSON key tables with a static_assert that each covers its struct. |
| Runner | `apps/runner` | Writes `parents.csv` for institutional parents. |
| Guard | `cmake/check_core_deps.cmake` | `fundamental_oracle.hpp` and `informed_trader.hpp` are includable only from `informed_trader.*`, with a self-test. |
| Python | `python/src/equilibrium_analysis/phase3_sanity.py`, `phase3_diagnostics.py` (D1, D3, DX-1..DX-3) and `phase2_long_horizon.py` (ST1-LH) | The gate (`--attempt 1` enforces exactly seeds 50,100-50,299; `1r` is the void rerun block), the explore mode, DX-1..DX-3. The explore mode cannot compute a maker number, and a test enforces that. |

Tests at the ADR-008 commit (1629eca): 378/378 CTest on gcc, gcc-release and MSVC; 283 pytest. Catch2 listed 314 test cases when the traders were first written. CI run 45779090154 is green on all 7 jobs at ec05bb6, the last code commit before the final-review fixes; a new run on the final HEAD is pending (section 9).

## 2. Design choices and how to defend them

- **The informed trader is deterministic and draws nothing.** Its decision is a function of s, r, its inventory and (p < 1) the visible depth. That keeps the common-random-numbers property: adding or removing an informed seat changes the arrival slot list by its own slot only. Defence: no stream to key, nothing to shift in another seat.
- **Entry is an IOC priced floor(s - entry) / ceil(s + entry).** No informed fill can occur inside the entry threshold, and the informed trader never rests an order. INF-PX checks this on every informed trade; it is also what rules out a leak, not the size of P1. In config A, the largest per-seed E / maker volume is -4.81, at or below -3 (entry), and informed fills inside the entry threshold are 0.
- **One lagged oracle per seat, lag fixed at construction.** Spec 4.6 wants one trader on the current value and others on a lagged one. The header review found that a read of the history ring could hand a "lagged" trader the current V, so the constructor asserts the lag and there is no defaulted lag argument. Lags 0, 5 and 20 were chosen because in the quiet regime V moves about 2 x sqrt(k) ticks over k steps (sigma_quiet x V_0 = 2 ticks per step): lag 5 is about 4.5 ticks, near the entry of 3, and lag 20 about 9 ticks, well beyond it.
- **Streams are keyed by seat index, not by a per-type count.** A seat swap that changes which seat holds a trader must not shift another seat's draws (ADR-004 amendment, 2026-11-25). The institutional trader draws one coin per parent on a schedule fixed by its config, never by the book.
- **The off arm of P2 is the same informed seat with entry 10,000.** It never triggers, so the arrival slot list, V and the noise intents match P-on exactly per seed. ACT-OFF checks that the off seat made no fill (0 in every seed).
- **P1 is measured on pnl_fund.** The lone maker is the only liquidity, so P1 is strongly negative by construction; the claim tested is the sign with the CI excluding zero.
- **MK1b and MK3 gate in config M only; MK2 gates everywhere.** With informed traders the maker's inventory component is negative by design, so MK3 would fail for the intended reason. MK2 (per-share income bounded by the half-spread plus 0.5) still catches accounting errors in the "too good" direction. User-approved 2026-11-25.
- **ANCHOR-F is a gate.** P2 alone can pass while the price drifts away from V. An unanchored price diffuses relative to V, so E|ref - V| grows like sqrt(t): d = ln(92.0 / 49.2) = +0.63 for the two windows. The bar is +0.15 on the upper CI end, under a quarter of that. P-off is expected near +0.6 and gave 0.650, which tests the rationale.
- **The participation limit (ADR-008).** Each IOC takes at most floor(p x D) of the D shares resting on the opposite side at prices it accepts. With p < 1, floor(p x D) < D, so that seat's IOC never empties the side it hits. The bound is per seat and does not compound across seats (review 6). Defence of p = 0.5: it is the first grid point in a written order, not the best value found. Alternatives rejected: passive informed orders (breaks INF-PX and the picking-off mechanism), small order_qty alone (ANCHOR-F too underpowered at order_qty 2), changing market or noise defaults (reopens the Phase 2 gate).
- **Configs, not defaults.** p = 0.5 lives in the committed configs; the `config.hpp` default stays 1.0, because a default of 0.5 would end ADR-008's "default = unchanged behaviour". The `config.hpp` header now says the informed and institutional defaults are not a tested population and points to `configs/phase3_f.json`.

## 3. The information boundary

- Only `InformedTrader` can obtain V, and only through its own oracle. `informed_trader.hpp` and `fundamental_oracle.hpp` are guard-restricted to `informed_trader.*`; `market.hpp` and `step_sink.hpp` are forbidden under `agents/`. The tokens `forStream`, `deriveSeed`, `Stream::`, `RunConfig` and `run.seed` remain banned under `agents/`. The institutional trader receives an `Rng`, never a seed.
- Only the engine submits or cancels. Agents return requests. Informed and institutional orders are IOC, so they fill or vanish in the step they are sent and inventory tracked through `onFill` is exact at every `act()`.
- The informed trader reads public depth through `BookView::depth` only when p < 1.
- Run-time checks in the gate, all passing in attempt 1: CONS (inventories and cash sum to zero over all accounts at every step), MK4 (no marketable maker orders, no rejected orders or cancels), CAP (|inventory| <= cap at every step), INF-PX (no informed trade outside s +/- exit, no informed resting fill), PAR (parent accounting identity and start-step schedule).
- Known limitation: the `OrderId` gap is a side channel (an agent could infer that other orders were submitted). It is documented in `agent.hpp` and carried forward.

## 4. Seeds and the forking paths

Every look at data that fed a decision is listed. Reserved seeds (50,000-50,999, ADR-006 note) are used for attempts only; exploration used 1-500 and 601-700.

| Look | Seeds | What was evaluated | Outcome | Decision made after it |
|---|---|---|---|---|
| Phase 2 exploration and its checks | 1-300 | Noise defaults (Phase 2) | lifetime 20 to 30 | Not Phase 3, listed because 1-300 are spent |
| ST1-LH long-horizon drift | 301-400 | Config M/N, 50,000 steps | No material drift | None |
| Step 1: F at the `config.hpp` defaults | 401-500 | 1 point | Target not met (ST1-F -0.064 FAIL, ST2-F 0.049 FAIL, ST3-F 0.9893 FAIL, ANCHOR-F 0.751 FAIL, cap share about 0.89, shortfall 0.660) | Write the step-2 grid |
| Step 2 grid | 401-500 | 12 points: cap [1000, 2000, 5000] x order_qty [20, 50] x institutional offset [5, 10] | No point meets every item. ST3-F fails everywhere (pooled 0.946 falling to 0.859); ANCHOR-F passes only at g11, g12 | Stop rule fires; advisor review 4 |
| D1 and D3 | existing step-1 and step-2 outputs, no new seeds | One-sided steps by regime and taker; aggregate-inventory regression | Informed-take share 0.876-0.926 at every point; D3 R^2 0.47-0.62, slope 1.17 to 11.6 | Step-3 grid written |
| Step 3 grid | 401-500 | 12 points: order_qty [10, 5, 2] x cap [5000, 10000] x offset [10, 20] | No point meets every item. g03/g04/g07/g08 fail ST3-F alone (pooled 0.944, 0.937, 0.975, 0.972); g11/g12 fail ANCHOR-F alone (upper CI ends 0.158, 0.151 against 0.15) | Stop rule fires; advisor review 5; user chose path B, then paused |
| Path-B grid | 601-700 | 8 points (p [0.5, 0.25] x order_qty [10, 5] x offset [10, 20]) and 4 paired p = 1 baselines | No point meets every item; ST3-F fails at every point (best 0.9894); ANCHOR-F fails at b03, b07, b08 | Config F fails the population items (user condition 3) |
| Attempt 1 | 50,100-50,299 | Gate, 5 configs | GATE FAIL on ST3-F alone | No attempt 2 |
| DX-2 | b01 outputs on 601-700 | Re-read of exploration data | See section 6 | Diagnostic only |

Counts: 37 evaluations of config F in total (1 + 12 + 12 + 8 + 4), on 401-500 (25) and 601-700 (12). Seeds 401-500 were used in three selection rounds (steps 1, 2 and 3). Seeds 501-600 and 701-900 were never used (901-999 are plumbing only): the planned confirmations on 501-600 (step 2/3) and 701-900 (path B) never ran because no point reached the stage of being confirmed. Seeds 90,001-90,002 were used once for a plumbing smoke of the gate with no values read.

Decisions taken after seeing data:

- **n = 100 became n = 200 for attempt 1** (and the path-B confirmation). Motivated after seeing ANCHOR-F near-misses and CI widths on exploration seeds (SE about 0.046 at n = 100; a true d of 0.055 passes about half the time at n = 100 and about 80% at n = 200). The bar (0.15) did not move.
- **ADR-008 and path B** were added after three exploration rounds failed. They change the population, not any threshold.
- **Attempt 1 was run after the exploration target failed.** The user chose this so that P1, P2, MK2, the M regression and the other F items would get a confirmatory test on reserved seeds. This spends one reserved block on a configuration known to fail ST3-F.
- **The b01 rule was written after the grid was seen.** "First path-B point in the written order that meets every target item except ST3-F" was fixed after the path-B grid result existed. It selects the first grid point in the order that was written before the grid ran.
- **The path-B confirmation (701-900) was skipped.** Condition 3 ended tuning once no point met every item, so b01 was never confirmed out of sample. Attempt 1 is b01's only out-of-sample test.
- **ST3-F was not revised** (user decision, 2026-11-25 and again at the exit).

Statements the record lacked, from the exit-review decisions entry:

- (a) The rule "first path-B point meeting every item except ST3-F" was written after the path-B grid was seen; it selects the first grid point, so it adds no selection beyond knowing b01 passed the other items.
- (b) b01's 701-900 confirmation never ran, so attempt 1 is b01's only out-of-sample test. ANCHOR-F moved from 0.017 (601-700, selected) to 0.054 on attempt 1, consistent with selection plus block-to-block variation: the p = 1 baselines moved from 0.05 to 0.00 between blocks.
- (c) P1 and P2 were blind: explore mode cannot read A, P-on or P-off. ANCHOR-F, ST1-F and ST2-F at b01 were seen once on 601-700, so their attempt values are confirmations.
- (d) The move from n = 100 to n = 200 was motivated after seeing ANCHOR-F near-misses on exploration seeds; the bar is unchanged.

Reserved seeds used: 50,000-50,299 (Phase 2 50,000-50,099; Phase 3 attempt 1 50,100-50,299). Next free: 50,300. Exploration seeds used: 1-500 and 601-700 (501-600 and 701-900 unused; 901-999 plumbing only).

## 5. Results: attempt 1, seeds 50,100-50,299 (n = 200), commit 78bf195

Hashes: A 7b3e8165fe5d8e30, P-on 60c08d16e6a40092, P-off 5f58017f9d84e758, F 9211aa76f603bd2d (as recorded in advance), M 6f0202a184f839bc. Every run at 78bf195, not dirty. Report: `data/sim_results/phase3_attempt1/gate_report.md`.

| Check | Config | Estimate [95% CI] | Threshold | Result |
|---|---|---|---|---|
| CONS, MK4 | all five | 0 violations; counters 0 | every seed | PASS |
| CAP, INF-PX | A, P-on, P-off, F | 0 violations | every step / trade | PASS |
| PAR | F | 0 violations | every parent | PASS |
| ACT-A0, ACT-OFF | A, P-off | 0 | 0 | PASS |
| ACT-A | A | 2,544 informed fills per seed | every seed >= 1 | PASS |
| **P1** | A | maker pnl_fund -170,694 [-208,180, -135,827] | CI strictly below 0 | PASS |
| **P2** | P-on vs P-off | mean d -1.837 [-1.906, -1.769] (mean abs(ref - V) 42.2 ticks on, 210.1 off) | CI strictly below 0 | PASS |
| MK2-A, MK2-P, MK2-F | A, P-on, F | -13.44 [-16.28, -10.76], -9.14 [-10.59, -7.72], -4.42 [-5.81, -3.13] | upper end <= 2.5 | PASS |
| ST1-F | F | 0.0075 [-0.0027, 0.0178] | CI inside +/-0.05 | PASS |
| ST2-F | F | 0.0021 [-0.0071, 0.0111] | CI inside +/-0.05 | PASS |
| **ST3-F** | F | **pooled 0.9812** (worst seed 50176: 0.9633) | pooled >= 0.99 and every seed >= 0.95 | **FAIL** (pooled bar; per-seed bar holds) |
| ANCHOR-F | F | 0.054 [-0.007, 0.116] | upper end <= 0.15 | PASS |
| Config M regression | M | ST1-M 0.0011, ST2-M 0.0035, ST3-M 0.9999, ACT-M 1,734 fills, MK1b-M 19,117, MK2-M 1.61, MK3-M -0.039 [-0.108, 0.028] | Phase 2 bands | PASS |

The attempt was not void: no integrity item failed. P1 and P2 hold for an informed trader at max_participation 0.5; they were not shown at p = 1.

Reported against expectations stated in advance:

- E + H = pnl_fund_T in every seed. E (A) = -153,170 [-160,372, -146,172]; H mean -17,524 [-53,046, 15,197], about 0 as expected, and it carries the variance (std 249,895). The largest per-seed E / maker volume is -4.81, at or below -3.
- Maker inventory component I is negative in A, P-on and F (adverse selection), as expected: I = -196,331 (A), -528,036 (P-on), -471,843 (F). S (spread component) is positive in each: 25,436, 79,594, 113,419.
- Lag ordering, as expected: lag 0 minus lag 5 = 1.99 [1.37, 2.60] ticks per share; lag 0 minus lag 20 = 15.6 [13.3, 18.0]. Per-seat pnl_fund per share: 13.99 (lag 0), 12.00 (lag 5), -1.64 (lag 20); the lag-20 seat's terminal pnl_fund is -41,437 [-95,440, 16,803], about 0.
- P-off ANCHOR d 0.650 [0.531, 0.762], near the +0.63 the sqrt(t) rationale predicts. P-on 0.581 [0.441, 0.723] (section 6).
- F seats: fills per seed 7,449 / 5,992 / 4,394 (lags 0/5/20); cap share 0 for each; institutional completed parents 20 per seed, mean quantity shortfall 0.158. F mean spread 5.62 ticks, bid and ask depth about 103, trades per step 2.94.

## 6. What the mechanism diagnostics found

### Where this stands for the user
ST3-F is a sanity check of the population (a book that is two-sided at the end of 99% of steps), not a spec check. With config F it is 98.1%. The diagnostics below do not establish what produces the other 1.9%. They show that informed seats thin the side that later empties, and that the two-sided share falls as informed seats are added (M 0.9999 with none, P-on 0.9961 with one, F 0.9812 with three), which suggests most of the gap comes with informed flow. ST3-F's cause is not established.

### The cap is a horizon (spec C10)
The exit rule cannot bound inventory in this book. Every informed trade takes liquidity and its price impact is permanent (noise limit orders are priced off the reference price, not V), so an unwind re-triggers entry. Holding the price near V needs aggregate informed inventory of about (V_t - V_0) / lambda plus the noise flow's cumulative imbalance; that grows like sqrt(t), so an inventory cap only sets the horizon over which the price stays anchored. D3 (earlier parameters, p = 1): slope 1.17 to 11.6 shares per tick; q95 of required aggregate |inventory| up to 8,527 at 10,000 steps and 19,067 at 50,000. Those D3 numbers came from order_qty 20-50, cap <= 5,000, p = 1, not from b01. At b01 the cap share is 0 for each F seat. Spec section 8 row and C10 are updated.

### DX-1: one informed seat does not anchor the price (P-on, attempt seeds)
P-on's ANCHOR d is 0.581 [0.441, 0.723], close to P-off's 0.650 and the unanchored 0.63. P2 passes because it is a fivefold cut in the level of |ref - V| (42 against 210 ticks), not because of anchoring. The informed seat in P-on is at its 10,000 cap in 15.1% of steps. The spec section 8 risk "price detaches" is answered only in F (three seats), only to 10,000 steps, and by aggregate cap capacity, not by the exit rule.

| Group | Seeds | Cap share, window A (1,001-4,000) | Cap share, window B (7,001-10,000) | Mean d [95% CI] |
|---|---|---|---|---|
| never capped | 98 | 0.0000 | 0.0000 | 0.192 [0.062, 0.325] |
| capped | 102 | 0.0894 | 0.5169 | 0.955 [0.729, 1.190] |

Mean abs(ref - V) is 168.7 ticks on steps with the informed seat at the cap and 19.6 ticks off it.

- **The expectation was not met.** It was written as "never-capped seeds have a CI upper end <= 0.15"; the upper end is 0.325. The escalation condition (d near 0.5 for never-capped seeds) did not fire.
- Reading: the cap carries most of P-on's detachment, but one seat at p = 0.5 and order_qty 10 does not fully anchor the price even below its cap.
- **Selection caveat:** "never capped" is selected on the path (seeds whose V wandered less, so the seat had less to absorb). The split is descriptive, not causal.

### DX-2: who took the emptied side (b01, seeds 601-700)
One-sided end-of-step rate: 0.0140 quiet, 0.0633 stressed (stressed above quiet, as expected), 0.0185 overall (16,679 of 900,000 steps). An informed seat took the emptied side in 67.8% of one-sided steps (down from 81-96% before ADR-008, as expected). The last taker of the emptied side was never informed (0 of 16,679): noise market orders 88.2%, institutional children 11.8%. That zero is not a finding about cause. It holds by construction under ADR-008: an informed IOC at p < 1 takes floor(p x D) < D, makers act before arrivals, and informed and institutional traders never cancel, so no informed seat can be the last taker. The table checks ADR-008's per-seat guarantee in the data. What it does show is that informed seats took from the emptied side in 67.8% of one-sided steps, so they thin the side and noise (88%) or institutional (12%) flow takes the last share. DX-2 does not apportion the one-sided steps by cause. The two-sided share falls with informed seats (M 0.9999 with none, P-on 0.9961 with one, F 0.9812 with three), which suggests most of the gap comes with informed flow. ST3-F's cause is therefore not established.

### DX-3: the level of mispricing (F, attempt seeds)
Mean abs(ref - V) over steps 1,001-10,000: 6.71 [6.59, 6.84] ticks in quiet steps, 33.75 [32.67, 34.86] in stressed steps, 9.37 [9.11, 9.65] overall. With entry 3, the mispricing a lag-5 seat sees (V moves about 4.5 ticks in 5 quiet steps) is small next to the level of 6.7 ticks. That is consistent with lag 5 earning 86% of lag 0's per-share profit (12.00 against 13.99) and with the maker's loss of 4.4 ticks per share in F (the arithmetic linking them is not computed here).

## 7. Config M regression and the open Phase 2 items

- Every config M check passes (section 5). Phase 2 attempt 1 (seeds 50,000-50,099) and this regression (50,100-50,299) are different seed blocks, so values differ slightly: MK2-M 1.61 against 1.66, MK3-M -0.039 against -0.013.
- **pnl_fund is no longer about 2 x pnl_mid.** In Phase 2, config M gave pnl_fund 37,930 against pnl_mid 18,927. Here, M gives terminal pnl_fund 17,204 and pnl_mid 18,372. This confirms the Phase 2 D2 reading: the earlier gap was the zero-mean term q_T (V_T - V_0), a random sample, not a leak and not a systematic marking effect. M has no informed traders, so nothing in this regression ties the price to V.
- **corr(q_{t-1}, dref_t) is still positive in M**: 0.0042 [0.0029, 0.0055] (Phase 2: 0.0034 [0.0017, 0.0052]); at lag 2, 0.0050 [0.0037, 0.0063]. In F it is -0.0015 [-0.0034, 0.0005] (lag 2: -0.0008 [-0.0028, 0.0011]), lower, as expected. F's value mixes two effects and does not explain M's. **The Phase 2 item is still open**: the cause of the level correlation between inventory and later price moves in a market without informed traders is not known.

## 8. Disclosures and limitations

### Disclosures

- **T1's trader tests were written with the code, not seen failing first.** This breaks the tests-first rule. The substitute was 7 mutation checks, made temporarily on the source and reverted from backups. The T1 driver's report (found in the session transcript) lists each mutant and the number of test cases that failed. The names of the catching test cases are not in that report, so they are not given here.

  | Mutant | Test cases failed |
  |---|---|
  | `gap > entry` changed to `>=` | 2 |
  | Buy price rounded with `ceil` instead of `floor` | 3 |
  | Child size changed to `parent_qty / slices` (shortfall no longer rolls on) | 3 |
  | Cap ignored when sizing | 3 |
  | Institutional RNG seat index fixed at 0 | 1 |
  | Parent closed one step late | 11 |
  | `AgentId` not attached to parent records | 3 |

  All seven were caught. The same driver reported that the io tests passed on first run, and that the `InformedTrader` constructor's lag assert has no death test because the repo has no pattern for them. The ADR-008 code (1629eca) was done tests-first: compile errors, then 6 failing p < 1 cases, then green. The Phase 1 precedent for accepting disclosure plus mutation checks was applied.
- **The ST3-F threshold (pooled 0.99, every seed 0.95) was carried over from Phase 2 without a rationale for a taker-heavy market.** That was the advisor's miss at the thresholds review (review 4, item 4); its 0.99 came from a noise-only market. A priori, stressed steps (about 9% of steps, V sd about 10 ticks per step) can be tracked only by emptying a side, so 0.99 may be too strict for any population with informed seats that track V. The threshold was not changed (user).
- **ANCHOR-F power.** At n = 100, a truly anchored price fails ANCHOR-F about 13% of the time (accepted 2026-11-25), and about 60% at order_qty 2. At n = 200 a point at d = 0.055 passes about 80% of the time. b01's attempt value is 0.054 with an upper end of 0.116, clearing 0.15 by 0.034; it was a pass on a block whose p = 1 baselines had moved from 0.05 to 0.00 between exploration blocks, so a repeat on another block could fail.
- **The attempt-1 parameters are set in configs, not as defaults** (section 2).
- **Phase 3 is frozen.** The diagnostics DX-1..DX-3 are report-only, have no gate role and feed no Phase 4a parameter.

### Limitations

1. ST3-F fails: pooled 0.9812; the per-seed minimum 0.9633 (seed 50176) holds against 0.95.
2. b01 had one out-of-sample test, the attempt (section 4(b)).
3. Anchoring is verified to 10,000 steps only, and only for three informed seats; one informed seat does not anchor the price (P-on d 0.581, DX-1). Longer runs must re-check ANCHOR and CAPSHARE.
4. P1 and P2 are shown for p = 0.5 only. P1's magnitude depends on p (config A fills floor(10p) shares).
5. In stressed steps the informed seats lag V by design: mean abs(ref - V) 33.75 ticks stressed against 6.71 quiet.
6. The one-sided book occurs in about 2% of steps (1.9% in the attempt, 1.85% in DX-2). The last taker is always noise or institutional flow (by construction under ADR-008), after informed seats have thinned the side; the cause of the 1.9% is not established.
7. The fixed-spread maker (half-spread 2) loses 4.42 ticks per share in F (MK2-F), so any maker result in F needs that baseline (section 9).
8. The institutional trader's mean shortfall is 0.158 over 20 parents per seed. Open parents at run end are censored (documented in `agent.hpp`).
9. The `OrderId` gap side channel (section 3).
10. A maker that cancels and reposts every step queues behind older noise orders; an order with lifetime 1 is never seen by a maker (carried from Phase 2).
11. Depth is copied per `act()` when p < 1 (exit-review item 9, non-blocking); add a `BookView` helper only if profiling flags it.
12. The `config.hpp` informed and institutional defaults are not a tested population.
13. MK1 (total maker pnl) stays reported only (user, 2026-11-25).

## 9. What is not done, and what Phase 4a inherits

Done: this walkthrough is committed (86d70d7); CI run 45779090154 is green on all 7 jobs at ec05bb6, the last code commit before the final-review fixes. Not done: pending: CI on the final HEAD after the final-review fixes (those fixes change code, so a new run is required before merge), user approval and merge into `master`.

Phase 4a inherits (also in `handoff.md`):

- **Population:** `configs/phase3_f.json` and its limitations (section 8).
- **Horizon:** anchoring was verified to 10,000 steps only. Longer runs re-check ANCHOR and CAPSHARE.
- **Baseline:** the half-spread-2 maker loses 4.4 ticks per share in F, so a 4b win over an untuned maker is too good by construction. In 4a, tune the widths on training seeds first.
- **One-sided book:** about 2% of steps, so the 4b no-rival fallback is exercised.
- **Seeds:** reserved 50,000-50,299 used, next block 50,300; exploration 1-500 and 601-700 used (501-600 and 701-900 unused; 901-999 plumbing only).

## 10. Interview questions

1. **"Your gate failed. Why is this a Phase 3 you can defend?"**

   The failure is one item, ST3-F, and it was declared before the run. Every check of the spec's Phase 3 sanity text passes: the maker loses to an informed trader with no noise (P1: -170,694 [-208,180, -135,827]) and |mid - V| is smaller with informed traders on (P2: 42 against 210 ticks). I did not change a threshold to make it pass, and declaring the failure first does not make it a pass. I do not know why it fails. DX-2's zero (informed seats never took the last share of an emptied side) is ADR-008's per-seat guarantee checked in the data, not a cause. What the data suggest is that informed seats thin a side and noise or institutional flow takes the last share, and that the two-sided share falls as informed seats are added (M 0.9999, P-on 0.9961, F 0.9812). ST3-F's cause is not established.

2. **"How do you know the informed trader doesn't leak?"**

   Three layers. It is the only agent with a `FundamentalOracle`, enforced by the guard's include rules and the banned seed tokens. Its lag is fixed at construction and asserted. INF-PX checks every informed trade against its own lagged signal (0 violations over every trade of every seed, in A, P-on, P-off and F), and no informed order ever rests. The size of P1 is not the evidence.

3. **"You ran several exploration rounds and then a reserved block. Isn't that tuning?"**

   There were 37 evaluations of config F on 401-500 and 601-700, listed in section 4. They produced a participation limit and a parameter set, not a passing gate. The attempt-1 rule picked the first grid point that met every item but ST3-F, and ST3-F failed anyway. What I cannot claim is that b01 was confirmed: its 701-900 confirmation never ran, so the attempt is its only out-of-sample test.

4. **"Why did you change n from 100 to 200 after seeing the data?"**

   ANCHOR-F is badly underpowered at n = 100 for points near d = 0.05 (SE about 0.046). I wrote the change down before any path-B number existed and left the bar at 0.15. It is a statement (d) in section 4, not a hidden choice. The cost is that the attempt used one more reserved block than planned.

5. **"One informed seat doesn't anchor the price. So what does P2 show?"**

   P2 shows that the level of |ref - V| falls fivefold with an informed trader on (42 against 210 ticks). It does not show anchoring: P-on's ANCHOR d is 0.581 against P-off's 0.650. DX-1 shows the seat is at its cap in 15.1% of steps, and that capped seeds carry d = 0.955. My expectation that never-capped seeds would sit at or under 0.15 failed (0.192 [0.062, 0.325]); that split is selected on the path, so I report it as descriptive.

6. **"pnl_fund was twice pnl_mid in Phase 2. What changed?"**

   In config M, which has no informed traders, pnl_fund is 17,204 against pnl_mid 18,372. The Phase 2 gap came from q_T (V_T - V_0), a zero-mean term, as the Phase 2 diagnostics said. This regression is consistent with that. The inventory/price correlation in M is still positive (0.0042) and I do not know why.
