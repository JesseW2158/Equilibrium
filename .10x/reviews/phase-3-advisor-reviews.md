# Phase 3 advisor reviews

## 1. Pre-Phase-3: long-horizon ST1 diagnostic pre-registration (2026-11-25)

Advisor on `claude-opus-5-5` (stated on its first line). Verdict: CHANGES REQUIRED, 5 blocking, all applied before the commit (c2428d5).

| # | Item | Blocking | Where |
|---|---|---|---|
| 1 | Rule for combining the four cells (worst cell; N primary; M never offsets N) | yes | spec of the diagnostic |
| 2 | An ST3 failure is a finding, never grounds to void the run; CONS/MK4 failure means a bug and a rerun on the same seeds | yes | same |
| 3 | An unevaluable seed is never dropped or imputed: the cell reads inconclusive | yes | same |
| 4 | Analysis code written, tested and committed before the run | yes | same; 548f5cf |
| 5 | At most one extension (seeds 401-500), decided in advance | yes | same |
| 6 | Build lineage: `git diff 9c43bb6` recorded; prefix check made a test, not an assumption | no | same |
| 7 | Band rationale independent of attempt 1; precision arithmetic written out | no | same |
| 8 | LH3/LH4 never change the reading; "covers 0" replaced by "inside the band" | no | same |
| 9 | The LH entry point cannot reach maker functions (a test) | no | same |

Result: no material drift (decisions.md, 2026-11-25).

## 2. Phase 3 header review (2026-11-25)

Advisor on `claude-opus-5-5`. Verdict: CHANGES REQUIRED, 3 blocking.

Answers given: no agent other than InformedTrader can obtain V (market.hpp and step_sink.hpp are guard-forbidden in agents/); every draw is book-independent; the overflow budget holds (filled notional at most 1e14); both Phase 3 sanity checks are runnable (arrival_rate = 0 passes validate()); the informed threshold guarantee holds for entries, unwinds and entries that reduce inventory (non-strict bound).

| # | Item | Blocking | Where |
|---|---|---|---|
| 1 | No defaulted lag arguments; asserts on the history window (an unchecked ring read could hand a "lagged" trader the current V) | yes | fundamental_oracle.hpp, market.hpp |
| 2 | No oracle counting rule: makeSeats builds each informed trader's oracle from its own config; SeatFactory takes the MarketGenerator; InformedTrader stores the oracle by value and asserts its lag | yes | engine.hpp, informed_trader.hpp |
| 3 | Guard: informed_trader.hpp includable only from informed_trader.*, with a self-test | yes | cmake/check_core_deps.cmake |
| 4 | ADR-004 wording (streams keyed by seat index; CRN count fixed by config and step); spec 4.3 aligned | no | ADR-004, spec |
| 5 | Open parents at run end: documented limitation; censoring independent of outcome | no | agent.hpp |
| 6 | First TWAP parent starts at gap_steps + 1, not into the empty book | no | config.hpp |
| 7 | Drain every seat; close a parent in drainParentRecords, not in act | no | engine.hpp, institutional_trader.hpp |
| 8 | Range checks on the double before the cast; bound non-strict | no | config.hpp |
| 9 | `unfilledQty()` ("quantity shortfall"), not "shortfall"; arrival_reference defined | no | agent.hpp |
| 10 | Sanity "|mid - V| on vs off" paired by seed; off arm = same informed seat with entry 10,000 so slot lists match; maker loss measured on pnl_fund, strongly negative by design | no | Phase 3 thresholds file |
| 11 | OrderId gap side channel: documented limitation | no | agent.hpp, limitations list |

Items 1-9 and 11 sent to the header driver; item 10 goes into the Phase 3 thresholds file.

## 3. Phase 3 thresholds review (2026-11-25)

Advisor on `claude-opus-5-5`. Verdict: CHANGES REQUIRED, 5 blocking, 9 non-blocking; all applied.
User decisions on items 1 and 4: approved (decisions.md).

| # | Item | Blocking |
|---|---|---|
| 1 | Resolve the OPEN item with the user: MK1b/MK3 gate in M only; MK2 gates in A, P-on, F | yes |
| 2 | INF-PX: every informed trade within exit of its lagged signal, no informed resting fill; leak ruled out by INF-PX, not by P1's size | yes |
| 3 | ACT-OFF (P-off inert) and ACT-A0 (no noise fills in A) | yes |
| 4 | ANCHOR-F gate with a stated sqrt(t) rationale | yes |
| 5 | Written exploration procedure; market and noise defaults not varied; explore mode enforced by a test | yes |
| 6 | ST1-F, ST2-F gated | no |
| 7 | Lag rationale; lag ordering reported | no |
| 8 | P1 mechanism E + H reported | no |
| 9 | Phase 2 correlation item reported in M and F | no |
| 10 | P2 is a mean of per-seed d; mid-only variant reported | no |
| 11 | Integrity failure voids the attempt | no |
| 12 | REPRO: config M byte-identical to 4f01469 before attempt 1 | no |
| 13 | PAR: parent accounting identity | no |
| 14 | All configs on one block; block budget noted | no |

## 4. Phase 3 exploration step-2 failure (2026-11-25)

Advisor on `claude-opus-5-5`. Verdict: CHANGES REQUIRED. Called by the step-2 stop rule.

| # | Item | Decision |
|---|---|---|
| 1 | H1 confirmed and refined: permanent price impact, so the cap is a horizon; ST1-F/ST2-F failures at small caps come from the same cause as ANCHOR-F | recorded in decisions.md |
| 2 | H2 confirmed: the binding quantity is passive replenishment (about 15 shares per step per side) against same-side informed demand; order_qty below 20 never tried | step-3 grid over order_qty [10, 5, 2] |
| 3 | H3 refined: shortfall follows the spread the informed create | offsets [10, 20] in the step-3 grid |
| 4 | ST3-F carried over without a rationale (advisor's own miss); do not revise now | user: unchanged; quiet-only argument on record |
| 5 | Diagnostics before the grid | user: D1 and D3 only |
| 6 | Spec C10: the exit rule cannot bound inventory | user: note added |
| 7 | ANCHOR-F power: about 13% false fail at n = 100 | user: one block, accepted |
| 8 | Passive orders rejected; per-step participation limit kept in reserve; market/noise not varied; P1/P2-only gate rejected | recorded |

## 5. Phase 3 exploration step-3 failure (2026-11-26)

Advisor on `claude-opus-5-5`. Verdict: CHANGES REQUIRED. Called by the step-3 stop rule.

| # | Item | Blocking | Decision |
|---|---|---|---|
| 1 | Present A (quiet-only ST3-F) and B (participation limit) as alternatives, with the cause argument; A's premise covers only the stressed part | yes | done; user chose B |
| 2 | Give the user the ANCHOR-F power figures (about 60% false fail at qty 2; up to about 50% at g07/g08 if d is about 0.06) | yes | done; user paused |
| 3 | If A: exact definition, tests first, one function for explore and gate | if A | not taken |
| 4 | If B: ADR, spec 4.6 amendment, header field with an inert default, tests and p = 1 REPRO before any grid; grid written first | if B | pending the user's resume |
| 5 | Record the fourth selection look at 401-500; 501-600 confirmation is the guard | no | recorded |

## 6. ADR-008 participation limit, before code (2026-11-26)

Advisor on `claude-opus-5-5`. Verdict: CHANGES REQUIRED, 5 blocking, 8 non-blocking. Design sound.

| # | Item | Blocking | Where |
|---|---|---|---|
| 1 | (1-p)^3 claim false (seats have different limits); per-seat bound instead | yes | ADR-008 |
| 2 | Spec 4.6 "never empties" false at p = 1 | yes | spec |
| 3 | p = 1 byte-identity defined exactly; bypass when p = 1; unit tests pin it | yes | ADR-008, decisions.md, code |
| 4 | Enforce n = 200 and exact seed blocks in phase3_sanity, tests first | yes | python |
| 5 | Forks: first point only; attempt-1 failure path; void rerun block; 901-999; step 2 override | yes | thresholds revision note |
| 6 | "Decision depends only on s and r" inaccurate | no | ADR-008 |
| 7 | Alternatives: helper, per-mille field; floor-of-double hazard | no | ADR-008 |
| 8 | Block comments in config.hpp, informed_trader.hpp | no | code |
| 9 | Engine test: p < 1 IOC fills in full, side non-empty, rejected_orders 0 | no | tests |
| 10 | Seat-consistency of max_participation in explore input checks | no | python |
| 11 | ST3-F expectation unpaired: paired p = 1 baselines on 601-700 | no | decisions.md |
| 12 | Effects of n = 200 on per-seed minimum and selection power stated | no | thresholds |
| 13 | Field last in struct and io table; io tests for omitted key and canonical output | no | code |

## 7. Pre-attempt-1 check (2026-11-26)

Advisor on `claude-opus-5-5`. Verdict: APPROVE. Non-blocking: stray `}` removed; F hash checked by hand against 9211aa76f603bd2d; commit before the build; P1 and P2 reported as for an informed trader at p = 0.5.

## 8. Phase 3 exit review (2026-11-26)

Advisor on `claude-opus-5-5`. Verdict: CHANGES REQUIRED, 5 blocking, 5 non-blocking. No leak, accounting bug or UB.

| # | Item | Blocking | Where |
|---|---|---|---|
| 1 | CI green on the approved HEAD, run id recorded; status.md updated | yes | status.md |
| 2 | P-on not anchored (0.581); spec 8 row; DX-1 | yes | decisions.md, spec, walkthrough |
| 3 | User decision record: exit with the FAIL; F as the 4a population; ADR-008 status and outcome | yes | decisions.md, ADR-008 |
| 4 | config.hpp defaults are not the tested population; promised cap-share and D3 note | yes | config.hpp comment |
| 5 | Forking-paths table in the walkthrough; statements (a)-(c) in decisions.md | yes | walkthrough, decisions.md |
| 6 | ST3-F mechanism after ADR-008 unexplained: DX-2 | no | diagnostics |
| 7 | F's mispricing level: DX-3 | no | diagnostics |
| 8 | M pnl_fund no longer about 2 x pnl_mid, confirming the Phase 2 D2 reading | no | walkthrough |
| 9 | Depth copied per act; helper if profiling flags it | no | none now |
| 10 | Phase 4a inheritance list in handoff.md | no | handoff.md |

## 9. Final review of the branch (final-reviewer, 2026-11-26)

Final reviewer on Opus 5.5 at 86d70d7. Verdict: FIX FIRST (records only). No code defect found. Its own gcc build: 376/376 non-slow tests; pytest 304; every number in walkthrough sections 5-7 and in status/handoff matches its source report.

| # | Item | Blocking | Fix (T7) |
|---|---|---|---|
| 1 | DX-2's "informed never the last taker" is true by construction under ADR-008, yet the records presented it as a cause (the orchestrator's wording) | yes | reworded in walkthrough, ADR-008, handoff, status; correction appended in decisions.md. ST3-F's cause is not established |
| 2 | CI and walkthrough state disagree across status, handoff, walkthrough | no | aligned |
| 3 | "Exploration 1-700 used" is wrong: 501-600 unused | no | 1-500 and 601-700 |
| 4 | DRAFT markers left in public headers | no | comment-only rewrite, orchestrator-approved |
| 5 | DX-3 "explains" overclaims | no | "is consistent with" (correction appended) |
| 6 | config_json.hpp key list misses max_participation | no | added |
| 7 | Explore accepted 901-999; gate did not require one commit across configs | no | 401-900; one commit; tests first; attempt-1 gate report reproduced byte-identical |
| 8 | No release-build test of lag wiring in makeSeats | no | engine test, caught a lag-0 mutation; 379 CTest tests |
