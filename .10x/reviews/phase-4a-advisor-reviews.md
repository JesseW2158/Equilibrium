# Phase 4a advisor reviews

## Review 1: ADR-009 pre-phase review (2026-11-26)

**Advisor model:** Opus 5.5 (claude-opus-5-5), stated on its first line.
**Verdict:** CHANGES REQUIRED, 6 blocking, 10 non-blocking. Every item applied in ADR-009 revision 2.

Code facts the advisor checked: trades.csv has step and both agent ids (output.cpp); V at end of step t is what fills in step t see (engine.cpp, market.step() first); summary.csv has mean_sq_inventory; the institutional stream is seat-index keyed and fixed under traders-first layout; seat index matters only in distribution, not per seed (Fisher-Yates over the seat-ordered list).

| Item | Finding | Disposition |
|---|---|---|
| B1 | V is a martingale (drift 0), so s(V_{t+h} - V_t) has mean 0 for every h: it is not the adverse-selection part, and h = 10 only adds variance | Gate on m_0 = s(V_t - p); h > 0 post-fill move is a look-ahead integrity check; reference-price markout at h = 10 reported; decomposition against c_t = end-of-previous-step reference; accounting ties (ADR-009 s6) |
| B2 | pnl_fund_T = E + H with E[H] = 0; tune on the edge E (same mean, far less variance) | EdgeAccumulator in apps/runner, edge_fund and inventory_fund in summary.csv; matrix on E (s1, s4) |
| B3 | Informed fill-price claim wrong (unwinds; lags; ADR-008 never empties a side) | Advisor's replacement wording adopted (s6) |
| B4 | Queue-front premise false: two same-width makers do not always quote the same prices | Conditioned statistic, p_market = 1 config, minimum qualifying count (s9) |
| B5 | ADR-006 needs a dated note on field tuning, eta, focal re-tune, later seeds | Drafted as ADR-009 s11; to the user for approval |
| B6 | Reading rules and release-build integrity missing | ADR-009 s10 |
| N1 | SEAT better powered on T (exchangeable seats), equivalence band; Bonferroni direction | SEAT gated on T volume share, 0.25 +/- delta; H rotations reported |
| N2 | T can decouple in level without ANCHOR ratio noticing | |ref - V| T vs F1 and informed inventory trend reported, direction stated (s8, s10) |
| N3 | argmin-g well defined; justify tie-break; max-bias; profitability; edges | All in s4 |
| N4 | Layout rationale overstated; F not reproduced seed for seed; REPRO | s3 |
| N5 | Seeds: no conflict; projection must include extension, N = 1, parallelism; seed guard; later exploration range | s7, s11 |
| N6 | N = 2 matrix is scope creep | Dropped from 4a (to 4c check 5) |
| N7 | phase3_sanity assumes one maker at seat 0; generalise with regression test | s9 |
| N8 | WC-FILLS also on shares | s10 |
| N9 | MK2 heuristic in multi-maker fields | Reported, not gated; accounting ties gate |
| N10 | Bootstrap details | Thresholds file |

## Review 2: ADR-009 revision 2 re-review (2026-11-26)

**Advisor model:** Opus 5.5 (claude-opus-5-5). **Verdict:** APPROVE, non-blocking notes. B1-B6 and N1-N9 resolved; N10 deferred to the thresholds file (done there).

Notes applied in ADR-009 revision 3 and the thresholds file: accounting tolerance scaled by |cash| + |q_T V_T| + |E| + |H|; account sums of edge_fund and inventory_fund are 0; signs per trade and composite sink; LOOK tests the per-seed numerator (expectation exactly 0), with a mechanical replication rule on 501-600 instead of an open-ended cause search; SEAT delta = 0.01 with a-priori reason and two failure modes; F1* added (number-of-makers contrast) and F1 checked against DX-3; institutional child can exceed 50 shares; queue-front test made implementable (arrival_rate 0 for priority, p_market 1 with large quote_qty for fills); integrity scope line; WC pooled over the four H rotations; Bonferroni family 13 after an extension; ADR-007 cross-reference at the 4b header review.

## Review 3: thresholds file before commit (2026-11-26)

**Advisor model:** Opus 5.5 (claude-opus-5-5). **Verdict:** CHANGES REQUIRED, 5 blocking, 12 non-blocking. All applied before the file was committed; ADR-009 revision 4 carries the matching lines.

Blocking: (1) integrity scope by log mode (TC configs are summary-only; CONS-T from summary.csv); (2) `--log full` wrote no summary.csv, so ACCT's runner tie and TUNE-CONF's T baseline were uncomputable: option A chosen by the orchestrator, the runner writes summary.csv in both modes via a composite sink; (3) account-sum tolerance scale; (4) replication rule made mechanical (same unit, 95% CI no Bonferroni, a cause voids only as a test-proven code defect; precedence and verdict after a false alarm); (5) void path complete (tuning and exploration rerun at the fixed build; second void stops 4a; 50,500-50,699 released if not used).
Non-blocking applied: default window and fill sources; bootstrap mechanics; ST1-T/ST2-T recorded as added; CAPSHARE-T trivial at cap 10,000 and an informed-inventory drift statistic; input checks; F1* = F1 if w* = 2; REPRO; exploration wording (T at w*; ACCT pass/fail only in explore mode); TUNE-CONF reporting; |ref - V| contrast form; integrity during tuning. Item 17 (interview points) noted: WC is an intersection-union test, Bonferroni conservative there; SEAT may be unpowered at a wide w*; reserved budget after 4a to raise with the user before 4b.

Confirmation of review 3 (same advisor, Opus 5.5): all five blocking items resolved. One new blocking item, applied: a seed whose status is not `running` fails MK4 and voids the attempt; it is not an input error, so the analysis does not refuse to run. One non-blocking item, applied: if a replicated flag finds no code defect, the void-rerun block is not used and 4a goes to the user. With these, the file is complete enough to freeze.

## Review 4 — tuning result (2026-11-26, Opus advisor)

Verdict: STOP-ASK-USER (narrow). No bug; the rule was applied correctly; the gate is predicted to fail on TUNE-CONF. Mechanism at narrow widths: the makers centre on each other, each informed IOC is capped at 10 shares, the 40-share wall never clears, and the price decouples from V. Change list: (1, blocking) record the predicted TUNE-CONF failure and get the user's go-ahead for attempt 1; (2) correct "20 + 10 + 5" to "10 + 10 + 10 = 30 of 40"; (3) near-tie, censoring and cap-bound notes; (4) POP-T predictions before exploration, and failures there go to the user; (5) the 4b ADR states the field is not an equilibrium and compares against the focal best response. Items 1-4 applied in decisions.md the same day (2026-11-26); item 5 waits for the 4b ADR.

## Review 5 — gate module against the frozen thresholds (2026-11-26, Opus advisor)

Verdict: CHANGES REQUIRED (2 blocking, 11 non-blocking).
- Blocking: replication must use exactly 501-600; a test seed override must not let gate mode run on 1-999, or explore mode on 50,000-50,999.
- Non-blocking: WC-MARKOUT numerator from the runner's edge_fund; the extra inventory_fund tie recorded; an unevaluable replication stays INCOMPLETE; replication checks hash and MK4; VOID wording for a replicated flag; w* and the grid pinned; explore does not read first_edge; log and run_meta mismatch is an input error; a distinct exit code for crashes; explore's lack of LOOK recorded; TC_WIDTHS derived from w*.
- All except the readings, which are recorded in decisions.md, go to the driver.

### Review 5 confirmation (2026-11-26)

CONFIRMED at 874e772. Both blocking items are fixed and tested. All 11 non-blocking items are present. The 17 gate configs are checked against phase3_f.json and the field definitions, and W_STAR_TUNED = 16. Nothing gated is reachable from explore mode.

## Review 6 — exit review (2026-11-26, Opus advisor)

Verdict: CHANGES REQUIRED. The gate reading is correct (FAIL; not void; no replication; no attempt 2). The WC-MARKOUT reversal is real; c_t, rotation pooling and per-share weighting are ruled out as artefacts. There is no leak and no accounting bug.

Changes:
1. Blocking: REPRO was missing before the attempt. It is run after the attempt and disclosed.
2. Blocking: the WC-MARKOUT mechanism is qualified. The "dilution" sentence is withdrawn and "sweeps" becomes a hypothesis.
3. Blocking: the attempt entry gains INF-DRIFT, the s8 REF-V evaluation, the not-rejected set, and "released" wording for 50,500-50,699.
4. Blocking: walkthrough.
5. Blocking: handoff and status.
6. 4b ADR carry-forward.
7. Post-hoc WC breakdown, with expectations written first.

Items 2, 3 and the expectations for 7 are applied in decisions.md on 2026-11-26.

### Review 6, section 4: what 4b must carry (as given by the advisor)
- (i) The field is three makers at 16 and is not an equilibrium: it is exploitable by about 28k per run, against ebar(16,16) of about -1.4k. 4b compares only against the focal baseline 10. Pre-register 12 as a sensitivity row before any 4b run.
- (ii) The ADR-006 / ADR-009 s11 re-tune of the focal baseline on u, once lambda is fixed, from the 701-900 data.
- (iii) Per-share adverse selection rises with depth. A "behind" placement or a markout-driven widening rule faces worse per-share selection. Condition the markout estimator on depth or state the limitation.
- (iv) The observable markout is badly biased. Reference markout at h = 10 against the true m_0:

  | Field | Width | ref10 | m_0 |
  |---|---|---|---|
  | H | 1 | -0.68 | -3.70 |
  | H | 4 | -4.54 | -17.0 |
  | T | 16 | about +4.9 | -0.3 to -0.46 |

  ADR-007 gets the cross-reference that ADR-009 s6 promised.
- (v) Keep 10,000 steps. Any longer horizon or narrower field re-checks ANCHOR and CAPSHARE. Columns w <= 4 depend on the cap.
- (vi) Censoring at 20: 4c check 6 needs the extended grid on 1,000-49,999, pre-registered, before it uses the collusive benchmark.
- (vii) The best rival is often a noise order, not a maker. T's inside spread is about 11 ticks, so the field at +/-16 sits behind noise liquidity.
