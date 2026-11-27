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
