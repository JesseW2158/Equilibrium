# Phase 4b advisor reviews

## Review 1: ADR-010 draft 1 and the ADR-006 second-reserved-block note (2026-11-26)

**Advisor model:** Opus 5.5 (claude-opus-5-5), stated on its first line.
**Verdict:** CHANGES REQUIRED. 8 blocking and 15 non-blocking items, all applied in ADR-010 revision 2 and the ADR-006 note. No information leak was found, and no bound defect in the section 2 formulas.

### Blocking

| Item | Finding | Disposition |
|---|---|---|
| B1 | The series must reach the logs (`StepSnapshot`, runner), so REPRO cannot be "byte-identical" as written | `StepSnapshot::pre_arrival_ref`; new last column of `market.csv`; REPRO redefined on the pre-existing files and columns; configs named |
| B2 | A fractional shift widens the quote by one tick; `m0` undefined with one rival side; double counting of `beta*OFI` in the fallback | Strict ADR-001 rounding kept, the widening stated and tested; the fallback chain gives `m0`, using the previous `m0` |
| B3 | The OFI window timing could look ahead; the `sigma` prior should be an RMS | Window t-W..t-1 with a test; RMS |
| B4 | A-NULL: truncated statistic, unstable ratio, data-dependent bound, D-off not paired | Absolute bound 0.5/f_max on the raw whole-run mean after burn-in; D-off with inert informed seats; DL-INERT |
| B5 | The 4c distinctness check was undefined and likely to fail on the floor | Shadow quotes on common inputs; `f_high` from {2, 4, 8} by a rule fixed now |
| B6 | Multiplicity family and sidedness not named | m = 3, one-sided at 0.05/3 |
| B7 | Carry-forward (v) and (iii) not addressed | POP-D reported; the depth limitation stated; D's own m_0 against the market `a` |
| B8 | INF-PX dropped; log modes not stated | Restored; log mode per arm |

### Non-blocking

N1-N15 applied:
- lifecycle (cancel and repost) stated and tested;
- span rule [1..t-1] for every agent; accessor renamed; constructor overload; memory figure;
- order-grouping property of the `a` estimator, and its timing;
- saturating price conversion;
- feedback through the dealer's own quotes reported, alternative recorded;
- inventory-limit reading rule for INV-BASE;
- power from B10-off;
- LOOK replication block 1,300-1,399;
- DL-FLOOR as a run_meta counter;
- the `a` prior computed by the C++ estimator;
- conventions stated (`h` cancels in `kappa`; the skew grid is not from `lambda`);
- guards keyed on dealer configs;
- predictions before the attempt, and the too-good trigger;
- the unpaired B10-against-TC(10) row with a Welch interval;
- config fields with ranges;
- ADR-006 note wording, block sizes, the destination of a released block, and the learning-episode mapping.

## Review 2: ADR-010 revision 2 re-review (2026-11-26)

**Advisor model:** Opus 5.5. **Verdict:** CHANGES REQUIRED. All 8 blocking items of review 1 are resolved. 4 new blocking and 6 non-blocking items were found, all applied in revision 3. The ADR-006 note: APPROVE.

| Item | Finding | Disposition |
|---|---|---|
| R1 | The guard blocked its own LOOK replication, and contradicted the plumbing dealer runs | Refusal on 1,000-1,299; replication-only mode on 1,300-1,399 with a trigger; section 4 reworded; guard tests |
| R2 | Power: no target, no cap, n not a multiple of 100 | Target: half-width at most half the bound, sd only from B10-off; n a multiple of 100, at most 500; n > 200 needs the user's confirmation |
| R3 | Shadow quotes on logged best prices saw B10's own quotes as rivals | A decorator at the focal seat's real act through `SeatFactory`; a byte-identity test |
| R4 | No export path for dealer diagnostics or the A-NULL statistic | A-NULL from the runner tool on D-off logs, with the burn-in stated exactly; diagnostics through `SeatFactory` pointers and `diagnostics()` into `run_meta.json` `dealers` |

Non-blocking items applied:
- N1: the definition and statistic of "binds", and B10's would-bind share.
- N2: REPRO compares `run_meta.json` key by key.
- N3: `a_prior` may be negative.
- N4: LOOK scope (k = 4); DL-CROSS comes from MK4 and BOOK.
- N5: reading rules, and the void path for the tools.
- N6: when the width formula holds.

## Review 3: ADR-010 revision 3 (2026-11-26)

**Advisor model:** Opus 5.5. **Verdict:** APPROVE. R1-R4 and N1-N6 are resolved, and no new blocking defect was found. Five non-blocking notes were applied at acceptance:
1. The guard covers every seed in 1-49,999 except the carve-outs.
2. "Binds" is defined one way everywhere, including B10's > 990 row.
3. The estimator's observation stream is shared, with the DL-ANULL-TIE cross-check.
4. The decorator is built over `makeSeats`, and the diagnostics are read before the engine is destroyed.
5. The order of steps is stated.

## Review 4: phase-4b-thresholds.md draft (2026-12-01)

**Advisor model:** Opus 5.5. **Verdict:** CHANGES REQUIRED: 7 blocking and 11 non-blocking items, all applied.

| Item | Finding | Disposition |
|---|---|---|
| B1 | The input checks contradicted each other on D-off | D and D0 are checked against B10, D-off against B10-off (hash checked, not run), and D-off against D in the informed thresholds |
| B2 | The guard was wider than ADR-010 s8 | Dealer configs are accepted only in replicate, plumbing and gate modes (the void block only after a recorded fix); measure accepts B10 and B10-off, shadow accepts B10 |
| B3 | The A-NULL tool refused reserved seeds; the invocation was not pinned; the two meanings of burn-in collided | Gate path keyed on the config hash; flags pinned; the statistic named by its sums; outputs with other flags are refused |
| B4 | The too-good trigger compared a pnl_fund value with an E benchmark | Trigger in E or pnl_fund; the magnitude argument written down |
| B5 | No path for a defect found after the attempt, or a defect in the analysis | Both paths added; a dealer defect voids all three gated items |
| B6 | Plumbing kept dealer PnL and markout on disk | Tool-owned directory, pass/fail and timings only, outputs deleted; the s4/s8 reading written down |
| B7 | REPRO before the attempt was missing | A precondition section: REPRO, predictions and the analysis commit, enforced by the analysis |

Non-blocking items applied:
- N1: the scale-free trigger (b) and `inventory_fund` reported.
- N2: volume share over steps 1,001-10,000; the act coverage of `limit_binding_share`.
- N3: the void re-derivation replaces the numbers by rule; the void block size; LOOK replication reuse.
- N4: missing output.
- N5: the one-sided bound and half-width mechanics.
- N6: the DL-INERT wording.
- N7: DL-ANULL-TIE in D, D0 and D-off.
- N8: the status line.
- N9: B10's hash equals TC_10's; an unexplained Welch row goes to the advisor.
- N10: the LOOK replication unit.
- N11: "point estimate".

## Review 5: thresholds confirmation (2026-12-01)

**Advisor model:** Opus 5.5. **Verdict:** CHANGES REQUIRED: 2 blocking and 6 non-blocking items, all applied. All items of review 4 are resolved.

| Item | Finding | Disposition |
|---|---|---|
| B1 | The gate path's hash list excluded D0, but DL-ANULL-TIE required it | Three hashes listed with their roles; every other hash refused |
| B2 | The two defect rules overlapped, and the file did not say which value decides | One test: a fix that changes any simulation output byte is a simulation defect and voids; every other defect is an analysis defect, and the corrected value decides |

Non-blocking items applied:
- N3: the expected hashes are written into the file.
- N4: a changed n follows ADR-010 s6, and the guards are updated in a recorded commit.
- N5: the LOOK void wording; the block is held for the user's decision.
- N6: "reruns", and these are the only reserved runs allowed before evaluation.
- N7: the tool refuses a dealer config outside `--gate` without `--plumbing` on 1,900-1,999; plumbing captures the output in memory.
- N8: the Welch row is two tests, so about 10% of clean runs exclude 0 by chance.
- Also added: the runner's whole-run `mean_sq_inventory` column is reported beside the gated window statistic.

## Review 6: thresholds second confirmation (2026-12-01)

**Advisor model:** Opus 5.5. **Verdict:** APPROVE. Every review 5 item is resolved. The hashes of B10 and B12 match 4a's TC(10) and TC(12), and the config differences were checked against the JSON files. Three wording notes were applied before the commit: the status-line parenthesis, the check that B12 equals TC_12, and pinning the configs to 2f36d34.

## Review 7: gate analysis (2026-12-02)
**Advisor model:** Opus 5.5. **Verdict:** CHANGES REQUIRED: 2 blocking (a missing seed must void, B10-off's hash check) and 13 non-blocking items, all applied (4ccbfd4).

## Review 8: gate analysis fixes (2026-12-02)
**Advisor model:** Opus 5.5. **Verdict:** CHANGES REQUIRED: 3 blocking crash paths that refused instead of voiding, and 2 hardening items, all applied (183fd6f).

## Review 9: attempt 1, too-good trigger (2026-12-02)
**Advisor model:** Opus 5.5. **Verdict:** CLEARED. There is no path from V or from current arrivals into the dealer (code inspection), and ACCT, LOOK and inventory_fund are consistent. The mechanism is the noise-set touch plus the public OFI shift.
- Required before the exit documents:
  - (1) a post-hoc money decomposition by account;
  - (4) record the false premise behind the predictions.
- Recommended:
  - (2) a public-data replay of the shift;
  - (3) extend the core include guard to `dealer/`;
  - the B10-off A-NULL mean.
- Wording:
  - the decomposition's c_t is partly set by D;
  - A-BIAS went the opposite way to carry-forward (iv);
  - INV-BASE reads cleanly.
- The Welch E row is a chance exclusion. A-NULL fails as found. 51,200-51,399 is released.
