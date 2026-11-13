# Current Handoff

> Each session overwrites "Current Handoff". Earlier handoffs are kept in the History section.

## From: Orchestrator (Opus), Phase 0 session → To: Orchestrator, Phase 1 session
**Date:** 2026-11-13
**Phase:** 0 approved by the user 2026-11-13 and merged into `master`. Next session: Phase 1 (order book) on branch `phase-1-order-book`.

### State
- Branch `phase-0-setup`, pushed to the private repo `JesseW2158/Equilibrium`. CI green on all 5 jobs at d45cce6 (run 43375151859).
- Walkthrough: `.10x/reviews/phase-0-walkthrough.md`.
- Done: Phase 0 approved, merged into `master`, pushed; branch `phase-1-order-book` created from the merged `master` and pushed. Start there.

### How Phase 1 should start (spec section 7, Phase 1)
1. Write the headers first: `core/include/equilibrium/types.hpp` (`Price`, `Qty`, `Cash`, strong `OrderId` and `AgentId`, `kMaxPriceTicks = 10^9`, max order quantity 10^5), and `order_book.hpp`.
2. The `submit()` result must carry the trades, the ids of resting orders cancelled by self-trade prevention, and the remaining resting quantity (ADR-001, advisor note). Decide whether the book enforces a post-only flag.
3. Advisor review of the headers (call point 1), using the `advisor` agent type.
4. Then drivers. The differential fuzz test against a naive O(n^2) reference matcher is the most important test of the phase.

### Phase 1 progress (mid-session, 2026-11-13)
- Headers reviewed (21f87a6). T1 book (7f6ee62) and T2 reference + fuzz (2b43af2) merged and verified; differential test passes. CI green on all 5 jobs (run 43528021696). Remaining: advisor exit review (re-dispatch if its verdict is not recorded in status.md), act on its change list, walkthrough, user gate.
- Agent worktrees are created from `master`, not the current branch: drivers had to copy the phase headers in. Next time, tell drivers in the brief to fetch phase headers with `git show <branch>:<path>`, or dispatch without worktree isolation when file sets do not overlap.
- Mismatches between book and reference are settled against the header comments, never by copying one implementation into the other.

### Phase 2 notes from the Phase 1 header review
- Engine: a maker's submit must return empty `trades` and empty `self_trade_cancelled`; assert in debug and count in the run summary (expected 0).
- `FixedSpreadMaker` needs the post-only clamp `bid = min(bid, rival_ask - 1)`, `ask = max(ask, rival_bid + 1)`: its last-trade fallback centre can cross a one-sided book.
- Ledger: a noise self-trade has buyer == seller (account 0); must net to zero without aliasing bugs.
- `BookView` holds a private `const OrderBook&` and its own `AgentId`; forwards `best`, `bestExcluding(self)`, `depth`, `referencePrice`, `lastTradePrice`; never `orders()`, `find()` or a free-argument `bestExcluding`. Public tape is its own struct (no agent ids).
- Spec 4.3 writes noise price as `ref -/+ ceil(offset)`; ADR-002's `floor(ref - offset)` / `ceil(ref + offset)` is right (ref can be a half). `Rng::exponential` can return 0, so ADR-002's "never at or above ref" should read "never above". Fix both wording points in the Phase 2 header review.

### Carried forward (from both advisor reviews)
- Phase 1: as above. The Catch2 test-case count (`tests/CMakeLists.txt:25`) is updated by hand: every driver brief must say so, and the orchestrator checks the new number against `grep -c '^TEST_CASE'`. Add fixtures for the `nlohmann/` prefix and `random_device` guard rules. `-Wsign-conversion` is now on, and local MinGW g++ catches it, so index arithmetic must use the right types.
- Phase 2:
  - One table driving both JSON parse and `toJson`, plus a compile-time trip-wire, as the first task, before adding config sections.
  - A Release/RelWithDebInfo preset and CI job; decide which preconditions stay checked when `assert` is off.
  - CMake options to build the core alone, with tests off, for the Emscripten job (avoids `catch_discover_tests` on a cross-compiled binary).
  - A non-throwing error path in the core for ledger overflow (Emscripten aborts on `throw`).
  - Replace the dependency guard's blocklist with an allowlist when adding the oracle-header rule (ADR-003).
  - A compile definition for the fixture directory instead of `__FILE__`.
  - Online max drawdown and mean squared inventory for `--log summary`.
  - Checked ledger arithmetic; the engine drops orders priced outside `[1, 10^9]`; fixed arrival slot list and `ArrivalOrder` stream (ADR-001, ADR-003, ADR-004).
- Phase 4b: settle the ADR-007 open items (does the reservation quote override placement; minimum rival size) before any 4b result; check that `a` is about 0 with informed traders off.
- Phase 4c: fix `lambda` (for `eta`) and the pilot for `S` before any learning run (ADR-005).
- Phase 6: the test-seed count `n` comes from a power calculation on training seeds, recorded before the first test run (ADR-006).
- Phase 7: verify Hart & Mas-Colell (2000) section 4(c), Hannan (1957) and Moulin & Vial (1978) before citing.

### Facts learned
- The `driver` and `advisor` agent types load from `.claude/agents/`; transcripts confirm `claude-sonnet-5-5` and `claude-fable-5-2`.
- No WSL. Local: MSVC (VS Build Tools 2026 through `scripts\msvc.cmd`), MinGW g++ 13.2, and a real CMake 3.29.2 at `C:\Strawberry\c\bin\cmake.exe`, useful for checking 3.x compatibility. CI runs CMake 3.31; local default is 4.4, which hides old-policy bugs.
- The 5-hour usage limit has killed agents three times. Resume them with SendMessage; commit verified work promptly.
- Parallel drivers that touch the same library need `isolation: worktree`. Leftover worktree folders can be locked by the graph-indexer plugin's database files; they are gitignored.
- Drivers' Python edits on Windows have twice introduced CRLF; `.gitattributes` enforces LF, so check.

### Confirm with the user before doing
- Merging to `master`. Making the repo public (Phase 7). Any change to `RevisedPortfolioWebsite`, and deploying (Phase 8).

---

## Handoff History

### Orchestrator, Phase 0 mid-session (2026-11-12/13)
Advisor pre-phase review applied (5 blocking), ADRs accepted, spec 2.1. T1-T7 done; CI green.

### Advisor (Fable) → Orchestrator (Opus), 2026-11-11
Spec revision 2 approved; Phase 0 to start with ADRs, agent definitions, `CLAUDE.md`, then the build skeleton.

### init-project → First active role (2026-11-11)
Project state initialized.
