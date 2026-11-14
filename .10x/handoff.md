# Current Handoff

> Each session overwrites "Current Handoff". Earlier handoffs are kept in the History section.

## From: Orchestrator (Opus), Phase 1 session → To: Orchestrator, Phase 2 session
**Date:** 2026-11-13
**Phase:** 1 (order book) at the gate. Advisor exit review APPROVE; CI green; walkthrough written. Waiting for the user's approval.

### State
- Branch `phase-1-order-book`, pushed. Walkthrough: `.10x/reviews/phase-1-walkthrough.md`. Advisor review record: `.10x/reviews/phase-1-advisor-reviews.md`.
- If the user approves: merge `phase-1-order-book` into `master` (no fast-forward, as Phase 0), push, create `phase-2-engine` from `master`, push, record the approval in `decisions.md` and `status.md`. Phase 2 then starts in a new session.
- If the user has not answered: do nothing beyond answering questions about Phase 1.
- Open question for the user: spec section 7 lists "the four cases in the brief" as Phase 1 tests, but the brief is deleted and the spec never names them. Either the user names them or the spec line is amended (needs approval).

### How Phase 2 should start (spec section 7, Phase 2)
1. Headers first (`MarketGenerator`, `FundamentalOracle`, noise flow, `Ledger`, `Agent`, `BookView`, `FixedSpreadMaker`, `SimulationEngine`, `StepSink`), plus the ADR-002 wording fixes below. Advisor header review (call point 1).
2. The first driver task is the config table refactor (one table for JSON parse and `toJson`), before any config section is added.
3. Phase 2 is large; split it into several driver tasks, serial where they share `core/`.

### Lessons from Phase 1 (process)
- Agent worktrees (`isolation: worktree`) are created from `master`, not from the current branch, so new headers on the phase branch are missing there. Either dispatch without isolation when file sets do not overlap, or tell the driver to fetch the headers with `git show <branch>:<path>` into the worktree and not to commit them.
- Writing a differential oracle blind from the header worked: the reference and the real book matched on the first run, and mutation testing showed the comparison has teeth. Repeat the pattern for the ledger if it is not trivially correct.
- Python edit scripts must use `encoding="utf-8"` (and `PYTHONUTF8=1` for heredoc scripts containing non-ASCII); the default cp1252 wrote an invalid byte into `decisions.md` once and silently skipped a replace once.
- Store each advisor review in `.10x/reviews/` when it arrives.
- Leftover worktree folders under `.claude/worktrees/` are locked by the graph-indexer plugin; they are gitignored. `git worktree prune` removes the registrations.

### Carried forward (from both advisor reviews)
- Every phase: the Catch2 test-case count (`EQUILIBRIUM_EXPECTED_TEST_CASES` in `tests/CMakeLists.txt`) is updated by hand and counts `--list-tests`, which excludes hidden (`[.xxx]`) cases. Every driver brief must say so. `-Wsign-conversion` is on and local MinGW g++ catches it.
- Phase 2:
  - From the Phase 1 reviews: the engine asserts that a maker's submit returns empty `trades` and `self_trade_cancelled` (debug assert, and a run-summary counter expected to be 0), and asserts `book.invariantViolation().empty()` every step in debug builds.
  - `FixedSpreadMaker` needs the post-only clamp `bid = min(bid, rival_ask - 1)`, `ask = max(ask, rival_bid + 1)`: its last-trade fallback centre can cross a one-sided book.
  - Ledger: a noise self-trade has buyer == seller (account 0); it must net to zero without aliasing bugs.
  - `BookView` holds a private `const OrderBook&` and its own `AgentId`; forwards `best`, `bestExcluding(self)`, `depth`, `referencePrice`, `lastTradePrice`; never `orders()`, `find()` or a free-argument `bestExcluding`. The public tape is its own struct (price, qty, aggressor, step; no agent ids).
  - Wording fixes for the Phase 2 header review: spec 4.3 writes the noise price as `ref -/+ ceil(offset)`; ADR-002's `floor(ref - offset)` / `ceil(ref + offset)` is right (ref can be a half tick). `Rng::exponential` can return 0, so ADR-002's "never at or above ref" should read "never above".
  - Every sanity threshold (hard rule 6) is committed on its own, before the run that tests it, so history shows it was fixed in advance. Say so in every driver brief.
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

### Orchestrator, Phase 0 session → Phase 1 session (2026-11-13)
Phase 0 approved and merged. Phase 1 to start with headers, advisor review, then drivers; differential fuzz test the key test.

### Orchestrator, Phase 0 mid-session (2026-11-12/13)
Advisor pre-phase review applied (5 blocking), ADRs accepted, spec 2.1. T1-T7 done; CI green.

### Advisor (Fable) → Orchestrator (Opus), 2026-11-11
Spec revision 2 approved; Phase 0 to start with ADRs, agent definitions, `CLAUDE.md`, then the build skeleton.

### init-project → First active role (2026-11-11)
Project state initialized.
