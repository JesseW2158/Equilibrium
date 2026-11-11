# ADR-001: Integer ticks and order book structure

**Status:** Proposed (Phase 0)
**Date:** 2026-11-11
**Spec:** sections 2 (C6, C11, C12), 4.1, 4.2

## Context

The brief keyed the book on `double` prices in a `std::map<double, std::deque<Order>>`. Two prices that should be the same level can differ in the last bit, so one level splits into two and priority breaks. A `deque` also makes cancelling from the middle of a level O(n).

## Decision

**Units.** `Price`, `Qty` and `Cash` are `std::int64_t`. A price is a count of ticks, so the tick size is 1 by definition. Cash is in tick-shares (price times quantity). Every order price, trade price, quantity and cash amount is an integer, and all matching and ledger arithmetic is exact.

**Where doubles are allowed.** Statistics derived from prices may be `double`: mid, value estimates, volatility, the fundamental value, PnL marked to fundamental. A `double` becomes a price only at quote construction, through an explicit rounding *away from the touch*: buy prices are floored, sell prices are ceiled. This keeps rounding from ever making a quote more aggressive than intended. The book itself contains no `double`.

**Identifiers.** `OrderId` and `AgentId` are distinct strong types (a struct wrapping an integer), so one cannot be passed where the other is expected. `AgentId{0}` is the noise account.

**Book.**

- Bids: `std::map<Price, Level, std::greater<>>`; asks: `std::map<Price, Level>`. `begin()` is the best price on both sides.
- `Level` holds a `std::list<Order>` in time priority and a running total quantity.
- `std::unordered_map<OrderId, Locator>` where the locator holds the side, the level's map iterator and the list iterator. Cancel is O(1) expected plus an O(1) erase of an emptied level through the stored map iterator.
- Order types: GTC limit, IOC limit, market (an IOC with no price bound). No FOK (C11).
- Trades execute at the resting order's price. `submit()` returns the trades it caused. The book does not know about agents' types, the ledger or the generator; `AgentId` is only a tag on each order.
- Self-trade prevention: if an incoming order would match a resting order with the same `AgentId`, the resting order is cancelled and matching continues. `AgentId{0}` is exempt, because the noise account stands in for many independent traders (C12).
- `bestExcluding(agent)`: the best bid and ask ignoring one agent's own orders. Makers price off this, never off a mid that contains their own quotes.
- Invariants, checked in tests and debug builds: best bid < best ask; no resting order with zero remaining quantity; each level's total equals the sum of its orders; every resting order is in the index and vice versa.

**Overflow budget.** Prices are around 10^4 ticks, orders around 10^2 to 10^3 shares, runs up to around 10^6 steps with at most around 10^2 trades per step. The largest cash magnitude is around 10^4 x 10^3 x 10^8 = 10^15, three orders of magnitude below `INT64_MAX` (about 9.2 x 10^18). Config validation bounds the inputs that feed this estimate.

## Consequences

- Price levels are exact and priority is unambiguous.
- Prices away from integer ticks cannot be expressed; this is a feature (every real venue has a tick).
- `std::map` plus `std::list` allocate per node. That is slower than a flat price-indexed array with intrusive lists, but each operation's cost is easy to state and defend. Performance is changed only if a measured run is too slow.

## Alternatives considered

- **`double` prices with an epsilon comparator:** rejected. It breaks the strict weak ordering a `std::map` comparator must have.
- **Flat array of levels indexed by price offset:** faster and cache-friendly, but it needs a bounded price range and recentring logic. Kept as a measured optimisation if ever needed.
- **`std::deque` per level:** O(n) cancel from the middle.
