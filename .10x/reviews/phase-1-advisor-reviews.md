# Phase 1 — advisor reviews

Condensed record of the two advisor reviews (Fable, `advisor` agent type), so later
sessions can check that each change list was applied. Wording is shortened; nothing is
added.

## 1. Header review (call point 1), commit 3f46211

**Verdict: CHANGES REQUIRED** — 2 blocking items, both documentation only. No correctness
defect in either header.

| # | Item | Blocking | Applied in |
|---|---|---|---|
| 1 | Validation precedence unspecified: state that checks run in enum order (quantity, price for Limit/Ioc, duplicate id for every type) | yes | 21f87a6 |
| 2 | ADR-001 says the locator holds the map iterator (O(1) level erase); the header finds the level by price. Deviation accepted; record an ADR amendment, a decisions entry and a walkthrough line | yes | 21f87a6 (ADR-001 amendment, decisions.md) |
| 3 | Tighten the `submit()` comment: "at least as good" spelt out per side; STP does not reduce incoming qty; Limit never drops; lastTradePrice = last fill, unchanged by STP; id reuse after an order leaves | no | 21f87a6 |
| 4 | `Locator` duplicates side and price held by the order: index on the list iterator alone | no | 21f87a6 |
| 5 | Move operations correct but untested: test them or delete them | no | tested (T1, `test_order_book.cpp:722-741`) |
| 6 | `[[nodiscard]]` on `cancel` | no | 21f87a6 |
| 7 | `invariantViolation()` also checks price and quantity ranges | no | 21f87a6 |
| 8 | "about 10^5 below INT64_MAX" reads as a subtraction | no | 21f87a6 (types.hpp, ADR-001) |

Answers given: `SubmitResult` is sufficient for the engine; STP rule is precise and the
book cannot end crossed; no post-only flag in the book (enforce passivity in the engine
in Phase 2); reject statuses are the right split, Market ignores price; `referencePrice()`
as double is exact over the whole range (cast the sum before halving); `BookView` wraps
the book and never forwards `orders()`, `find()` or a free-argument `bestExcluding`.
Phase 2 notes are carried in `handoff.md`. Fuzz-test plan: bug flags in the reference to
prove the test can fail, coverage counters with minimums fixed in advance, compare
`depth`, `find`, `orderCount`, independent property checks, orchestrator-written STP
expectations against common-mode error, varied stream profiles.

## 2. Exit review (call point 2), head 2b43af2

**Verdict: APPROVE.** No blocking items.

- Q1 correctness: no defect, no reachable UB. Walk iterator validity, termination, and the
  order "total, then index erase, then list erase" (the key is read from the node) checked.
  `invariantViolation()` is logically complete.
- Q2 differential strength: genuine; the clean first run is believable. Residual risk:
  both drivers are the same model reading the same header, so "blind" is not statistical
  independence. Conservation formula `submitted = 2*traded + dropped + stp + cancelled +
  resting` is right; the brief's single-count version was wrong.
- Q3 `[slow]` split with a 600 s timeout: acceptable; keep the tier size.
- Q4 `book_fuzz.cpp`: not too much machinery; cut nothing functional.
- Q5 spec 7 tests: all present, except "the four cases in the brief", which cannot be
  traced because the brief was deleted.

Non-blocking notes and what was done:

| # | Note | Done |
|---|---|---|
| 1 | Every mutant lives in the reference; break the real book locally (5 mutants) and record what fires | Done; results in the walkthrough |
| 2 | `invariantViolation()` never returned non-empty in a test; engine should assert it every step in debug | Seen firing under mutant (a); engine assert added to the Phase 2 handoff |
| 3 | `decisions.md` had a cp1252 dash (invalid UTF-8) | Fixed; cause was a Python edit without `encoding=` |
| 4 | STP2 and STP3 section titles in `test_reference_book.cpp` were wrong | Renamed |
| 5 | "Minimums written before the first run" cannot be shown from history | From Phase 2, commit each threshold before the run that tests it (handoff) |
| 6 | "The four cases in the brief" untraceable | Named by the user at the gate; spec line amended; three named unit tests added |
| 7 | Comments for `pick()` (non-uniform draw, why buckets) and `finish()` (cross-check, not a new property) | Added |
| 8 | Generator never makes two fields invalid at once, nor a negative quantity | Comment: covered by hand tests only |
| 9 | CTest label for the slow cases | `LABELS slow` added |
| 10 | Store review texts; stale lines in status and handoff | This file; status and handoff rewritten at the gate |
