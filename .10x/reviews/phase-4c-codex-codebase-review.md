# Phase 4c: Codex codebase review, 2026-12-23

Four read-only parts, sources of f3dcb3f inlined on stdin (tests left out for size): core, io and
apps, Python library, Python gates. Verdict of each part: REVISE. 89 numbered findings (core 21,
io and apps 16, library 25, gates 27; LIB 2 and GATES 10 are the same defect, and several others
overlap). The orchestrator read the code at the cited sites and decided as below.

## Do the recorded results stand?

Yes. A read-only audit of every recorded run of phase2_attempt1 (200 seed-runs), phase3_attempt1
(1,000), phase4a_attempt1 (3,400), phase4b_attempt1 (1,000), phase4a_tune (26,400) and
phase4b_measure (400) found none of the conditions the findings need:

- trades.csv row count and last seq equal run_meta `stats.trades` in every full-log run;
  market.csv ends at the last completed step; every run completed;
- directory, metadata and config seeds agree; each batch is a contiguous block; one clean commit
  and one config hash per batch, and one commit per attempt;
- every summary has each account exactly once, only finite values, and exact integer conservation;
- the measure files have 200 distinct seeds per arm, one setting, boolean true flags, positive
  share counts and no non-finite value.

The audit does not cover phase4b_distinct (no batch directories to read) or parents.csv.

## Core

| # | Decision |
|---|---|
| 1 agents receive earlier agents' parent records | FIX (information boundary; no current agent reads them) |
| 2 SummaryAccumulator with a changed account count | FIX, already in the learner branch (`consistent()`) |
| 15 bare sibling include passes the agents/ check | FIX (matters for learn/) |
| 16 macro include | FIX (refuse an include the guard cannot parse) |
| 18 spaced `std ::` samplers, std engines | FIX |
| 19 self-test matches the generic introduction | FIX (registered self-tests pin file and line, so none is affected) |
| 3, 4, 5, 8, 11, 12, 13, 14 | Not fixed: need a caller that reads past a span, invalid enum values, a moved generator, or inputs outside what validate() and the engine allow |
| 6, 7 | Not fixed: need offsets within about 1e-13 of a tick; the configs use 1, 3 and 10 |
| 9, 10 | Not fixed: need cash near 1e16, or a prior and memory outside the configs |
| 17 string literals containing comment marks | Not fixed: no such literal in core; noted as a guard limit |
| 20 scanning agents/ directly | Not fixed: the registered test scans core/include and core/src |
| 21 sequential order ids | Known, accepted earlier |

## io and apps

| # | Decision |
|---|---|
| 1, 2, 3, 5, 6, 7 `measure` input checks | FIX (4c does not use `measure`, but it feeds a gate) |
| 4, 10, 16 `shadow` output | FIX: refuse an existing --out, check close, write nothing on an overflow |
| 9 stdout failure in `measure` | FIX |
| 14 shadow dealer params without the calibration keys | FIX (the distinctness run uses it) |
| 8, 11, 12 | Not fixed: hand-edited references, read errors, two runners on one directory |
| 13 noise self-trade rounding in E | Not fixed: at most one rounding unit on the noise account, and it would change recorded bytes |
| 15 duplicate JSON keys | Known, documented in config_json.hpp |

## Python library

FIX: 1, 2, 3, 4, 5, 6, 7, 8, 10, 12, 13, 15, 16, 19, 20, 24, 25.
Not fixed: 9 and 11 (direct library calls only; the CLIs pass the full block), 14 (operator repeats
a batch), 17 and 18 (finished post-hoc report; cells with an almost empty base, exact zero gaps),
21 (DX-2 needs D3), 22 and 23 (infinite quantity, prices near 2^61).

## Python gates

FIX: 1-10, 12-20, 24-27.
Not fixed: 11 (a string "NaN" in a config the runner would refuse), 21 and 22 (balances at the
int64 limit), 23 (parent_qty 0, refused by validate()).

## Status

Core, io and apps fixes, and LIB 6 and 12: merged 2026-12-23 (84b4bbd). Python fixes:
merged 2026-12-23 (fc8d15f); the four gate reports on the recorded data are byte-identical before
and after. Known limits: load_cell cannot see a seed that every cell lacks (LIB 7), and the new
tuning checks have not run on recorded 4a tuning data. No threshold, statistic or
verdict rule changes; the four gates are re-read on their recorded data before and after.
