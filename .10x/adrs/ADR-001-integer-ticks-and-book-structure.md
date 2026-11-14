# ADR-001: Integer ticks and order book structure

**Status:** Accepted (Phase 0, advisor review 2026-11-12); amended 2026-11-13 (Phase 1 header review)
**Date:** 2026-11-11, revised 2026-11-12 after advisor review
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
- `std::unordered_map<OrderId, Locator>` where the locator holds the side, the level's map iterator and the list iterator. Cancel is O(1) expected plus an O(1) erase of an emptied level through the stored map iterator. *(Amended 2026-11-13, see below: the index holds only the list iterator.)*
- Order types: GTC limit, IOC limit, market (an IOC with no price bound). No FOK (C11).
- Trades execute at the resting order's price. `submit()` returns the trades it caused, plus the ids of resting orders it cancelled through self-trade prevention and the quantity left resting, so the engine's ownership and lifetime tables never go stale (exact result type fixed in the Phase 1 header review). The book does not know about agents' types, the ledger or the generator; `AgentId` is only a tag on each order.
- Self-trade prevention: if an incoming order would match a resting order with the same `AgentId`, the resting order is cancelled and matching continues. `AgentId{0}` is exempt, because the noise account stands in for many independent traders (C12).
- `bestExcluding(agent)`: the best bid and ask ignoring one agent's own orders. Makers price off this, never off a mid that contains their own quotes.
- Invariants, checked in tests and debug builds: best bid < best ask; no resting order with zero remaining quantity; each level's total equals the sum of its orders; every resting order is in the index and vice versa.

**Valid prices.** An order price must lie in `[1, kMaxPriceTicks]`, with `kMaxPriceTicks = 10^9`. The engine drops any order request outside that range (ADR-002 says what noise does). Order quantities are at least 1 and at most `10^5` (noise sizes are clamped to `noise.max_order_qty <= 10^5`; agents' limits are validated the same way).

**Overflow budget.**

- *One trade:* `|qty * price| <= 10^5 x 10^9 = 10^14`. That is a factor of about 10^5 below `INT64_MAX` (about 9.2 x 10^18), so a single product can never overflow.
- *Typical run:* prices around 10^4 ticks (config caps the opening price at 10^6, and the rule in `validate()` keeps a four-sigma path of `V` within a factor of ten). Trades are around 10^1 to 10^3 shares, about 10 per step, over at most 10^6 steps. An account's cumulative cash is then about 10^4 x 10^3 x 10 x 10^6 = 10^14.
- *Worst case:* bounded inputs could still, in principle, exceed `INT64_MAX` over a full run (every order at maximum size and maximum price for 10^6 steps).
- *So the ledger uses checked arithmetic:* every add and multiply on `Cash` and `Qty` checks for overflow first. An overflow stops the run with an error instead of wrapping, because signed overflow is undefined behaviour. The checks cost almost nothing next to a map lookup. UBSan in CI is the second line of defence.

## Consequences

- Price levels are exact and priority is unambiguous.
- Prices away from integer ticks cannot be expressed; this is a feature (every real venue has a tick).
- `std::map` plus `std::list` allocate per node. That is slower than a flat price-indexed array with intrusive lists, but each operation's cost is easy to state and defend. Performance is changed only if a measured run is too slow.

## Alternatives considered

- **`double` prices with an epsilon comparator:** rejected. It breaks the strict weak ordering a `std::map` comparator must have.
- **Flat array of levels indexed by price offset:** faster and cache-friendly, but it needs a bounded price range and recentring logic. Kept as a measured optimisation if ever needed.
- **`std::deque` per level:** O(n) cancel from the middle.

## Amendment, 2026-11-13 (Phase 1 header review)

**Change.** The id index is `std::unordered_map<OrderId, std::list<RestingOrder>::iterator>`. The order's side and price are read from the order itself, and its level is found again by price. A cancel therefore costs one expected-O(1) hash lookup plus O(log L), where L is the number of price levels on that side, instead of the O(1) level erase through a stored map iterator described above.

**Why.** Bids and asks are maps with different comparators (`std::greater<>` and `std::less<>`), so their iterators have different types. Storing the map iterator would need a variant of two iterator types, or one map type with reverse iteration for bids. Either costs more to explain than it saves: L is tens to hundreds, so the lookup is a handful of comparisons next to a hash lookup. One stored iterator instead of two also means fewer invalidation hazards, and the index holds no copy of side and price that could disagree with the order.

**Reviewed by** the advisor at the Phase 1 header review, which accepted the deviation on condition that this amendment be recorded.
