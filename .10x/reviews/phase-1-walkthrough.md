# Phase 1 walkthrough — Order book

**Branch:** `phase-1-order-book` · **Status:** advisor approved (exit review), CI green, approved by the user 2026-11-13
**Spec:** sections 4.1, 4.2 and 7 (Phase 1) · **ADR:** ADR-001 (amended 2026-11-13)
**Advisor reviews:** `.10x/reviews/phase-1-advisor-reviews.md`

## 1. What was built

A limit order book with price-time priority, and a differential fuzz test that checks it
against an independently written naive book.

| Piece | Where |
|---|---|
| Units, limits, strong ids | `core/include/equilibrium/types.hpp:16-26` (`Price`, `Qty`, `Cash`, `kMaxPriceTicks = 10^9`, `kMaxOrderQty = 10^5`), `:30-41` (`OrderId`, `AgentId`), `:44` (`kNoiseAgent`) |
| Book interface and its specification | `core/include/equilibrium/order_book.hpp` — `submit()` rule in the comment above `:154`; result type `SubmitResult` `:77` |
| Data structure | `order_book.hpp:204-209`: bids `std::map<Price, Level, std::greater<>>`, asks `std::map<Price, Level, std::less<>>`, `Level` = `std::list<RestingOrder>` + running total, id index `unordered_map<OrderId, list::iterator>` |
| Validation | `core/src/order_book.cpp:190-202` |
| Matching walk (one template for both sides) | `order_book.cpp:48-90`; the two "crosses" predicates `:207-213` |
| Self-trade prevention | `order_book.cpp:60-68` |
| Resting a Limit remainder | `order_book.cpp:216-223`, `addResting` `:36-42` |
| Cancel | `order_book.cpp:227-241`, `removeResting` `:22-32` |
| `bestExcluding` | `order_book.cpp:93-103` |
| `referencePrice` | `order_book.cpp:269-281` |
| Invariant check | `order_book.cpp:303-327`, per side `:132-178` |
| Unit tests (37) | `tests/core/test_order_book.cpp`; STP cases `:744-837`; the brief's four cases `:159` and the end of the file |
| Naive reference book | `tests/core/reference_book.{hpp,cpp}` — one flat vector, linear scans |
| Fuzz harness | `tests/core/book_fuzz.{hpp,cpp}` — generator, comparison `compareSnapshots` `:248`, property checks `checkSnapshot` `:780`, coverage minimums `defaultTierMinimums` `:185` |
| Harness self-tests | `tests/core/test_reference_book.cpp:351-421` |
| Differential test | `tests/core/test_order_book_differential.cpp:37` (default tier), `:54` (hidden long tier) |
| Guard self-tests added | `nlohmann/` prefix and `random_device` (`tests/CMakeLists.txt`) |

### How a submit works

1. Validate, in a fixed order: quantity, then price (Limit and Ioc only), then
   duplicate id. The first failure is returned and nothing changes.
2. Walk the opposite side from its best price. At each level, take orders front to back
   while the incoming order has quantity left and the level's price crosses its limit (a
   buy meets asks `<= limit`, a sell meets bids `>= limit`, a Market order meets any
   price).
   - A resting order from the same agent (not the noise account) is cancelled whole, and
     the incoming quantity is unchanged.
   - Any other resting order trades `min(both)` at the resting price. A partly filled
     resting order stays at the front.
3. A Limit order's remainder rests at the back of its level. An Ioc or Market remainder
   is dropped.
4. The result carries the trades (each with the resting order's quantity after the
   fill), the ids cancelled by self-trade prevention, and the quantity left resting. From
   that alone the Phase 2 engine can keep its ledger, ownership and lifetime tables exact.

## 2. Design choices and why

| Choice | Why |
|---|---|
| Integer ticks, `int64_t` everywhere in the book | One price level per price, exactly. With `double` keys a level can split in two. One trade's notional is at most 10^14, a factor of about 10^5 below `INT64_MAX`. (ADR-001) |
| `std::map` of `std::list` plus an id index | Best price is `begin()`. Cancel from the middle of a level is O(1) on the list. Every cost is easy to state. A flat price array would be faster, but needs recentring; it stays a measured optimisation for if a run is ever too slow. |
| **Deviation:** the index stores only the list iterator; the level is found again by price | Bids and asks have different comparator types, so their map iterators are different types. Storing one would need a variant or reverse iteration. Cost: cancel is a hash lookup plus O(log L), with L in the tens. The advisor accepted it; ADR-001 has a dated amendment. |
| Errors returned as a status, never thrown | The core must build for WebAssembly, where exceptions are off by default. A rejected order changes nothing, which the fuzz test checks. |
| A fixed validation order | The reference was written blind from the header. An order that is invalid in two ways must give one documented answer, or the two books could legitimately disagree. |
| Market orders ignore their price field | Noise draws every random variate whether it is used or not (ADR-002). Rejecting a meaningless field would add a failure mode for nothing. Tested with prices 0, -5 and `kMax + 1`. |
| Self-trade prevention cancels the resting order and keeps walking; noise exempt | Spec C12. The noise account stands in for many independent traders, so its "self-trades" are trades between different people. |
| No post-only order type | It would be a fourth path through `submit()` to fuzz, and it would turn a maker's pricing bug into a silently missing quote. Makers stay passive by pricing against `bestExcluding` (ADR-007); from Phase 2 the engine asserts that a maker's submit never trades. |
| `referencePrice()` returns `double` | A mid can be a half tick. The integer sum (at most 2x10^9) is cast to double before halving, so the result is exact. A test pins 999,999,999.5. |
| Not copyable, movable | The index holds iterators into the lists, so a copy would point into the original book. A move transfers nodes, so the iterators stay valid. This is tested. |
| The walk written once, templated over the side | Bids and asks differ only in comparator and crossing test. Two copies would drift. |

## 3. Results

All numbers were run by the orchestrator, not taken from a driver's report.

**Build and tests.** 144/144 CTest tests (141 before the three brief-case tests were added at the gate) on MinGW g++ 13.2 (Debug) and MSVC (Debug).
CI run 43528021696 is green on all five jobs: Linux GCC, Linux Clang with ASan and
UBSan, Windows MSVC, Python 3.12 and 3.14. The Clang job is the only run that can see
iterator misuse.

**Differential fuzz test.**

| Tier | Size | Result | Time |
|---|---|---|---|
| Default (in CTest, tagged `[slow]`) | 1,000 streams x 200 ops + 50 x 2,000 = 3x10^5 ops | no mismatch | 8.9 s gcc; 30 to 64 s MSVC Debug, depending on machine load |
| Long (hidden, `[.long]`, seeds from 100,000) | 5,000 x 2,000 = 10^7 ops | no mismatch | 5 min 52 s gcc |

After every operation the harness compares: the full `SubmitResult` or cancel result;
both sides' `orders()` in priority order; `best()`; `bestExcluding` for every agent, for
noise, and for an agent with no orders; `lastTradePrice`; `referencePrice` (exact);
`depth` at 0, 1, 3 and all levels; `find` on a live and a dead id; `orderCount`;
`invariantViolation()` on both books. Independent property checks then run on the real
book from its public API (book not crossed, priority order, depth totals, trade prices
within limits, per-order quantity accounting) and need no reference.

**Coverage.** The minimums are in `book_fuzz.cpp:185`. The driver reports writing them
before the first run, and all were met then. History cannot show that order, because
the minimums arrived in the same commit as the results (see section 4). Values from the
default tier, with minimums in brackets: multi-price sweeps 16,055 (3,000); partial fills
of resting orders 44,564 (8,000); STP cancels with no trade 11,753 (500), followed by a
trade 14,740 (500), followed by resting 9,148 (500); noise self-trades 8,875 (300);
Market into an empty side 11,850 (300); each reject status at least 1,648 (1,500); cancels
of live, partly filled, filled, STP-cancelled, already cancelled and never-issued ids,
all above their minimums; empty-book states 7,668 (3,000).

**Can the test fail? Planted bugs in the reference (13).** Each defect switched on alone
in the reference: LIFO within a level, strict crossing, trade at the incoming price, STP
off, STP on noise, STP past the end of the walk, STP consuming quantity, Ioc remainder
resting, a partial fill losing priority, `bestExcluding` dropping a shared level, Market
honouring its price, `lastTradePrice` from the first fill, depth using original
quantity. All 13 are caught within the first 52 streams (5% of the tier), 12 of them at
stream 0. The weakest is "STP past the end of the walk": caught at stream 2, and in only
76 of 300 streams.

**Planted bugs in the real book (5, advisor request).** Each was applied locally, run,
and reverted. None was committed.

| Mutation of `order_book.cpp` | Fuzz test | Check that fired | Unit tests |
|---|---|---|---|
| (a) new orders join the *front* of their level (`:39`) | caught, seed 1, op 5 | `orders(Sell)` priority order | invariant: "the id index entry for order 2 ... points at a different node" |
| (b) a buy crosses only on `<` (`:209`) | caught, seed 1, op 13 | `SubmitResult` (missing trades) | 10 assertions fail |
| (c) STP cancel leaves the id in the index (`:65`) | caught, seed 1, op 15 | `orderCount()` | invariant: "the id index holds 2 orders but the levels hold 1" |
| (d) a fill does not reduce the level total (`:72`) | caught, seed 1, op 13 | `depth(Sell, 1)` | invariant: "ask level 100 has total 10 but its orders sum to 6" |
| (e) an emptied level is not erased (`:86-88`) | **hang**: infinite loop, killed at the 600 s timeout | none: the walk spins on an empty level | also hangs (killed) |

Mutant (e) is the honest weak spot. A leftover empty level does not produce a wrong
answer; the walk loops for ever on it. CTest's timeout turns that into a failure, but
only after 120 s (unit tests) or 600 s (`[slow]` cases), and the report says "timeout",
not "empty level". This is acceptable for a test suite. It is also why the invariant
check matters for Phase 2: the engine should assert `invariantViolation().empty()` every
step in debug builds.

## 4. What did not go to plan

- **Worktrees started from `master`.** Agent worktrees are created from the default
  branch, not the phase branch, so both drivers had to fetch the new headers by hand. I
  merged their files by hand and checked the copied headers were byte-identical. Future
  briefs will say how to get the headers.
- **Test-case count.** The count check counts `--list-tests`, which leaves out hidden
  cases, so it is 117, not 118. There is a comment at the line.
- **Slow tests.** Comparing everything after every operation makes the default tier take
  30 to 64 s on MSVC Debug (measured on two runs), against a 120 s CTest timeout and slower CI runners. I gave
  the two `[slow]` cases a 600 s timeout and a `slow` label (`ctest -LE slow` for a fast
  loop) instead of shrinking the tier. The advisor agreed.
- **Encoding slip.** One of my edit scripts wrote a cp1252 dash into `decisions.md`.
  The advisor spotted it and it is fixed. Edit scripts now pass `encoding="utf-8"`.
- **"The four cases in the brief."** Spec section 7 listed them, but the brief was
  deleted and the spec never named them. At the gate the user named them, and the spec
  line now lists them. Case 3 (walk to the next level) was already a unit test
  (`test_order_book.cpp:159`). Cases 1, 2 and 4 were covered only in pieces or by the
  fuzz test, so each now has its own named unit test at the end of `test_order_book.cpp`.
  These were written after the code. Instead of being seen to fail first, they were
  checked against mutants (a) and (b), which break cases 2 and 4.
- **"Blind" is not fully independent.** Both drivers are the same model reading the
  same header, so a shared misreading is possible. Mitigations: six self-trade
  expectations fixed by me from the header before either book existed, two advisor
  reads, and property checks that do not use the reference.

## 5. Interview questions

**1. Why integer ticks, and why not `std::map<double, ...>`?**
Two prices that should be the same can differ in the last bit of a double, so one price
level becomes two and time priority breaks. A `double` comparator with an epsilon also
breaks the strict weak ordering that `std::map` requires. With integer ticks every
price is exact, and arithmetic cannot overflow: one trade's notional is at most
10^5 x 10^9 = 10^14. A double becomes a price only when a quote is built, rounded away
from the touch (buys floored, sells ceiled).

**2. Walk me through self-trade prevention. Why cancel the resting order and not the incoming one?**
While matching, if the next resting order belongs to the same agent, that resting order
is cancelled whole and matching continues. The incoming quantity is not reduced, so the
agent still trades against everyone else. Cancelling the resting order is the usual
"cancel resting" policy. It suits makers here: their newest instruction (the incoming
order) reflects their current view, and the stale quote is the one to drop. Own orders
beyond where the walk stops are untouched (test STP2). The noise account is exempt
because it stands for many independent traders. A Market order that meets only its own
orders trades nothing and cancels them (STP6). That is legal, and cannot happen in
practice here because makers cancel before reposting.

**3. How do you know the book is correct, not just that the tests pass?**
Three layers. First, 34 hand-computed unit tests, including six self-trade cases whose
expected results were fixed from the specification before the code existed. Second, a
differential test: a deliberately naive book, written independently from the same header
(a flat vector with linear scans, sharing no code), gets the same 300,000 random
operations, and every observable output is compared after every operation. A hidden tier
runs 10 million. Third, the test itself is tested. Thirteen bugs planted in the
reference, and five in the real book, are each caught, most within the first few
operations of the first stream. The one exception, an empty level left behind, shows up
as a hang that the test timeout catches.

**4. What is the complexity of submit and cancel?**
Cancel: an expected-O(1) hash lookup for the order, an O(log L) map lookup for its level
(L price levels on that side), O(1) list erase, and O(1) map erase if the level empties.
Submit: O(log L) to insert a new level if it rests, plus O(1) per resting order consumed
or self-trade-cancelled, plus O(1) per emptied level. `bestExcluding` is proportional to
the excluded agent's orders at the top of each side, normally one. ADR-001 originally
said the locator would hold the map iterator for an O(1) level erase. I chose to find the
level by price instead, because the two sides' iterators are different types. That is
recorded as an ADR amendment.

**5. Why does `submit()` return the self-trade-cancelled ids and the resting quantity, not just the trades?**
Because the engine keeps tables the book does not know about: who owns each order, and
when each noise order expires. If a submit silently removed an order (self-trade
prevention) or left part of it resting, the engine's tables would go stale, and a later
cancel would hit an order that is already gone. The result carries everything needed to
update those tables without asking the book again. The conservation identity
`qty = traded + resting + dropped` is checked per order in the fuzz test.

## 6. Carried to Phase 2 (in `handoff.md`)

- The engine asserts that a maker's submit returns no trades and no self-trade cancels,
  and asserts `invariantViolation().empty()` every step in debug builds.
- `FixedSpreadMaker` needs the post-only clamp, because its last-trade fallback can
  cross a one-sided book.
- `BookView` wraps the book and never exposes other agents' ids.
- A noise self-trade has buyer equal to seller in the ledger.
- From Phase 2, every sanity threshold is committed on its own before the run that tests
  it.
