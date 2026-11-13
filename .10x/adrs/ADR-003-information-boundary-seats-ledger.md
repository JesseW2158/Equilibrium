# ADR-003: Information boundary, seats and engine-owned ledger

**Status:** Accepted (Phase 0, advisor review 2026-11-12)
**Date:** 2026-11-11, revised 2026-11-12 after advisor review
**Spec:** sections 2 (C7, C8), 4.4, 4.5

## Context

A market-making result is only meaningful if the maker could not see the future or the fundamental, and if every share and every tick of cash is accounted for. In the brief, agents held a pointer into the book, and the only accounting test ("no negative inventory") was wrong: a market maker is short about half the time.

## Decision

**Who can see what.**

- Agents receive a `const BookView&`: depth, best bid and ask, `bestExcluding(self)`, the reference price, and the public trade tape (price, size, aggressor side, step; no agent ids).
- Only `InformedTrader` is constructed with a `const FundamentalOracle&`. No other file under `agents/` may include the oracle header. This is checked mechanically by the dependency-guard test (created in Phase 0 for the core's standard-library rule, extended with this rule when `agents/` first exists in Phase 2), not just by review.
- Makers cannot see each other's inventory, cash or parameters. They see rivals only through the book and the tape.
- An agent is told about its own fills through `onFill`, and about nothing private to anyone else.

**Who can act.** Agents return order and cancel *requests*. Only the engine calls `book.submit()` and `book.cancel()`. The engine assigns order ids and rejects a request that is malformed (non-positive size) or that cancels an order the agent does not own.

**Seats.** The engine holds a list of seats. A run's configuration names the agent type and parameters in each seat; each seat gets a fixed `AgentId` from 1 upward. The research default is four maker seats, two or three informed traders and one institutional trader, plus the noise account. A seat's identity carries no advantage, because makers act in an order reshuffled every step (below).

**Step order.**

1. `market.step()` advances the fundamental and the regime.
2. Expired noise limit orders are cancelled.
3. Makers act in an order shuffled every step from the engine's `MakerOrder` stream: each cancels its quotes and posts new ones. A maker later in the order sees quotes posted earlier in the same step; this averages out over steps and is listed as a limitation.
4. Arrivals. The engine builds a fixed slot list for the step: one slot per noise order drawn this step, one per informed trader, one per institutional trader. Every trader gets a slot whether or not it will submit. The list is shuffled from the `ArrivalOrder` stream. Each slot then acts in turn, seeing the book as it is at that moment, and its order (if any) matches immediately. The length of the list depends only on the noise stream and the seat configuration, never on the book, so the shuffle consumes the same random numbers in any two runs with the same seed (ADR-004).
5. Each trade updates the ledger and is delivered to the agents involved through `onFill`.
6. The `StepSink` receives a snapshot.

`step()` is the engine's public unit of work. `run(n)` is a loop over `step()`. The engine never owns an event loop, so the browser demo can drive `step()` from a timer.

**Ledger.** The engine owns one `Ledger`: inventory (`Qty`) and cash (`Cash`) per `AgentId`, changed only by trades. Every trade moves `qty` shares from seller to buyer and `qty * price` cash from buyer to seller. Invariants checked every step in tests and debug builds: inventories sum to 0 and cash sums to 0 over all accounts including noise.

**PnL.** Logged two ways: marked to mid (`cash + q * mid`) and marked to fundamental (`cash + q * V`). Headline numbers use the fundamental mark, because a maker moves the mid it would otherwise be marked against.

## Consequences

- An accounting bug shows up the step it happens, as a broken sum, rather than as a suspicious final PnL.
- The book can be tested and fuzzed with no agents at all.
- A seat can later be given to a different driver (for example a browser visitor) without changing the engine; this is why "seat takeover" is cheap future work.
- The engine is a mediator, so adding an agent type never touches the book.

## Alternatives considered

- **Agents call the book directly (the brief):** no single place to enforce ownership, information limits or accounting.
- **Each agent keeps its own cash and inventory:** conservation could not be checked, and an agent could misreport.
- **Fixed maker order each step:** with equal prices, time priority would hand one seat the front of the queue every step and decide the results silently.
