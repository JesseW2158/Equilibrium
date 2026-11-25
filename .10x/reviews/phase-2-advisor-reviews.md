# Phase 2 — advisor reviews

Condensed record of the advisor reviews (Fable, `advisor` agent type; the reply's first
line gave its model ID, `claude-fable-5-2`). Wording is shortened; nothing is added.

## 1. Header review (call point 1), commit 2d9944d

**Verdict: CHANGES REQUIRED** — 4 blocking items. None needs a header change before drivers
start. Items 1-3 gate the commit of the sanity thresholds; item 4 gates the guard task.
The first dispatch stalled (stream watchdog, 600 s) and was resumed with its context.

| # | Item | Blocking | Done |
|---|---|---|---|
| 1 | Thresholds: no retry protocol and no stated exploration target. Fresh reserved block per attempt (50,000-50,999, 100 seeds each), each attempt logged in `decisions.md`, re-tuning on 1-999 only; maker parameters fixed before exploration; note the reserved range against ADR-006 | yes | thresholds file, ADR-006 note |
| 2 | MK3: Pearson undefined if `q` is constant; ±0.03 has no PnL meaning. Add an activity floor; primary MK3 in PnL units, CI of `mean(I)/mean(S)` inside a band; correlation reported only | yes | thresholds file |
| 3 | MK1 can fail on variance of `I` alone; add MK1b (CI of mean `S` > 0) and state the reading of "MK1 fails, MK1b passes" in advance | yes | thresholds file |
| 4 | Agents allowed `rng.hpp`/`config.hpp` could rebuild V from the master seed. Agents get their own `*Config` and a built `Rng`, never a seed or `RunConfig`; guard fails on `forStream`, `deriveSeed`, `Stream::`, `RunConfig`, `run.seed` under `agents/` | yes | guard task brief |
| 5 | `makeSeats` runs before the engine that owns the oracle; Phase 3 would change the constructor. Engine builds seats itself or takes a factory given the oracle | no | engine.hpp |
| 6 | State after `LedgerOverflow` unspecified; require an engine-level halt test | no | engine.hpp; engine task |
| 7 | `ownOrders()` order unspecified (platform-dependent with a hash map): ascending `OrderId` | no | agent.hpp |
| 8 | `BookView` copyable: an agent could keep it and read the book outside its turn | no | agent.hpp |
| 9 | `Fill` has no tape `seq` | no | agent.hpp |
| 10 | Snapshot carries no per-trade records (needed for markouts, Phase 5, demo); add `TradeRecord` span and `trades.csv` | no | step_sink.hpp; runner task |
| 11 | `Informed` stream index by trader instance shifts on a seat swap; key per-seat streams by seat index | no | Phase 3 header review (handoff) |
| 12 | ADR-007's `ref(t)` (start of arrival phase) is not observable through `BookView`; same for sigma | no | Phase 4b header review (handoff) |
| 13 | Constructor ignores `config.seats` when given seats; `--steps` must overwrite `run.steps` before `validate()` | no | engine.hpp; runner task |
| 14 | Thresholds: Python conservation check from `agents.csv`; `status == Running` in MK4; MK2 as a bootstrap upper bound; ST1/ST2 at ±0.05; report spread, depth per side, trades per step | no | thresholds file |
| 15 | `config_json.hpp` comment: `seats` array format and the `seats[i].type` error field | no | config_json.hpp |

Answers given: step order and the fixed slot list are sound, no draw is book-dependent;
the expiry rule is sound (an order with lifetime 1 is never seen by a maker); the
implementation must drop filled noise orders from the expiry table. No route from
`BookView`, `Agent` or `Fill` to the fundamental, the ledger or other agents' ids;
side channel: sequential `OrderId`s let an agent count others' orders (limitation).
`FixedSpreadMaker` cannot cross, self-trade or invert. Use `std::get_if`/`std::visit` on
the variant in the core, never `std::get` (throws). `SeatConfig` as a variant with the
vector index as the seat's identity is a good choice. ADR-002 amendment and spec 2.2
approved.
