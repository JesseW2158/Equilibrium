# Current Handoff

> Each session overwrites "Current Handoff". Earlier handoffs are kept in the History section.

## From: Orchestrator (Opus), Phase 2 session (in progress) → To: next orchestrator session
**Date:** 2026-11-24
**Phase:** 2 in progress on `phase-2-engine`. Task list and state: `status.md` "Phase 2".

### State
- Headers are final after the advisor header review (record `.10x/reviews/phase-2-advisor-reviews.md`). Thresholds are committed (a58238d) and must not change.
- Tasks run serially when they share `core/` or `tests/CMakeLists.txt`. Planned order: T1 config, T2 market+noise, T3 ledger, T4 BookView+maker, T5 engine, T6 guard, T8 runner, T9 CI/WASM, T10 sanity.
- Every brief must say: update `EQUILIBRIUM_EXPECTED_TEST_CASES` by hand (counts `--list-tests`, hidden cases excluded); thresholds are committed alone before their run; no git state changes.

### Runner facts for T10 (T8b)
- Layout: `<out>/seed_<n>/run_meta.json` always; `market.csv`, `agents.csv`, `trades.csv` under `--log full`; `<out>/summary.csv` under `--log summary`. `--out` must be empty or absent. Exit 3 if any seed halted.
- `run_meta.json` `git_commit` ends in `-dirty` if tracked files were modified at BUILD time: build the sanity runner from a clean, committed tree (`gcc-release` preset is fastest).
- `parseConfig` validates the file's own `run.steps` before `--steps` applies, so a config file must itself be valid.
- Drivers working in parallel must use separate build trees (two Ninja builds in one tree can corrupt it).

### Requirements from the header review that land in later Phase 2 tasks
- T5 engine: an engine-level ledger-overflow halt test (two test agents trading 10^5 at 10^9 with noise off); filled noise orders leave the expiry table; `ownOrders()` ascending id; `TradeRecord`s in the snapshot.
- T6 guard: allowlist; `agents/` may include only `equilibrium/{types,order_book,agent,config,rng}.hpp` and `equilibrium/agents/*`, `fundamental_oracle.hpp` only from `informed_trader.*`; fail on tokens `forStream`, `deriveSeed`, `Stream::`, `RunConfig`, `run.seed` under `agents/`.
- T8 runner: `--steps` overwrites `run.steps` before `validate()`; `trades.csv` under `--log full`.
- T10: CONS check in Python from `agents.csv`; attempts and config hashes recorded in `decisions.md`.

### Carried to later phases
- Phase 3 header review: per-seat streams keyed by seat index, not trader instance (advisor item 11; `rng.hpp` `Informed` comment); lagged oracle, one oracle per trader with its lag fixed; `OrderId` gap side channel listed as a limitation.
- Phase 4b header review: ADR-007's `ref(t)` at the start of the arrival phase is not observable through `BookView` (advisor item 12); same for the maker's sigma estimate. Settle the ADR-007 open items; check that `a` is about 0 with informed traders off.
- Limitations list: a maker that cancels and reposts every step queues behind older noise orders at its price; an order with lifetime 1 is never seen by a maker.
- Phase 4c: fix `lambda` (for `eta`) and the pilot for `S` before any learning run; learning runs skip seeds 50,000-50,999 (ADR-006 note).
- Phase 6: test-seed count `n` from a power calculation on training seeds, recorded before the first test run.
- Phase 7: verify Hart & Mas-Colell (2000) section 4(c), Hannan (1957), Moulin & Vial (1978) before citing.

### Facts learned
- The `advisor` agent type ran on `claude-fable-5-2` this session (it states its model ID on the first line when asked). Its first dispatch stalled (stream watchdog, 600 s); SendMessage resumed it with context intact.
- `uv add numpy` took about 12 minutes on a cold cache.
- No WSL. Local: MSVC via `scripts\msvc.cmd`, MinGW g++ 13.2, CMake 4.4 (and 3.29.2 at `C:\Strawberry\c\bin\cmake.exe`), Node (no Emscripten: the WASM job is CI-only).
- Python edit scripts must use `encoding="utf-8"`; drivers' Python edits have introduced CRLF before.

### Confirm with the user before doing
- Merging to `master`. Making the repo public (Phase 7). Any change to `RevisedPortfolioWebsite`, and deploying (Phase 8).

---

## Handoff History

### Orchestrator, Phase 1 session → Phase 2 session (2026-11-13)
Phase 1 approved and merged; Phase 2 to start with headers and the config table refactor.

### Orchestrator, Phase 0 session → Phase 1 session (2026-11-13)
Phase 0 approved and merged. Phase 1 to start with headers, advisor review, then drivers; differential fuzz test the key test.

### Orchestrator, Phase 0 mid-session (2026-11-12/13)
Advisor pre-phase review applied (5 blocking), ADRs accepted, spec 2.1. T1-T7 done; CI green.

### Advisor (Fable) → Orchestrator (Opus), 2026-11-11
Spec revision 2 approved; Phase 0 to start with ADRs, agent definitions, `CLAUDE.md`, then the build skeleton.

### init-project → First active role (2026-11-11)
Project state initialized.
