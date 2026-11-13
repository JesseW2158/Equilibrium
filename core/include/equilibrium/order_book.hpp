#pragma once
// Limit order book with price-time priority. See ADR-001 and spec section 4.2.
//
// The book matches orders and nothing else. It knows nothing about agent types,
// the ledger, the generator or the engine; an AgentId is only a tag on each order,
// used for self-trade prevention and bestExcluding. Only the engine calls submit()
// and cancel() (ADR-003).
//
// Every price and quantity is an integer (ticks, shares). The only double is
// referencePrice(), a statistic derived from prices.
//
// Errors are returned as values, never thrown: the core must build for
// WebAssembly, where exceptions are disabled by default.

#include "equilibrium/types.hpp"

#include <cstddef>
#include <cstdint>
#include <functional>
#include <list>
#include <map>
#include <optional>
#include <string>
#include <unordered_map>
#include <vector>

namespace equilibrium {

enum class OrderType : std::uint8_t {
    Limit,  // good till cancelled: matches what it can, the rest rests at its price
    Ioc,    // immediate or cancel: matches what it can at its price or better, the
            // rest is dropped
    Market, // an IOC with no price bound; NewOrder::price is ignored
};
// There is no fill-or-kill (spec C11) and no post-only flag: makers stay passive by
// pricing against bestExcluding (ADR-007), and Phase 4b tests that they never cross.

struct NewOrder {
    OrderId id;      // assigned by the engine; must not equal a resting order's id
    AgentId agent;
    Side side = Side::Buy;
    OrderType type = OrderType::Limit;
    Price price = 0; // [kMinPriceTicks, kMaxPriceTicks]; ignored for Market
    Qty qty = 0;     // [kMinOrderQty, kMaxOrderQty]

    bool operator==(const NewOrder&) const = default;
};

// One execution. Always at the resting order's price.
struct Trade {
    OrderId resting_id;
    AgentId resting_agent;
    OrderId incoming_id;
    AgentId incoming_agent;
    Side aggressor = Side::Buy;  // the incoming order's side
    Price price = 0;
    Qty qty = 0;
    Qty resting_remaining = 0;   // resting order's quantity after this fill; 0 means
                                 // it was filled completely and left the book

    bool operator==(const Trade&) const = default;
};

// submit() checks an order in the order listed here and reports the first failure:
// an order with a bad quantity and a bad price is InvalidQuantity.
enum class SubmitStatus : std::uint8_t {
    Accepted,
    InvalidQuantity,  // qty outside [kMinOrderQty, kMaxOrderQty]
    InvalidPrice,     // Limit or Ioc price outside [kMinPriceTicks, kMaxPriceTicks];
                      // never for Market, whose price is ignored
    DuplicateId,      // id equals the id of an order resting in the book; applies to
                      // every type, including Ioc and Market, which never rest
};

// Everything the engine needs to keep its own tables (ledger, order ownership,
// noise lifetimes) in step with the book (ADR-001).
struct SubmitResult {
    SubmitStatus status = SubmitStatus::Accepted;
    std::vector<Trade> trades;                   // in execution order
    std::vector<OrderId> self_trade_cancelled;   // resting orders removed by
                                                 // self-trade prevention, in the
                                                 // order they were met
    Qty resting_qty = 0;  // quantity of the incoming order now resting in the book
                          // under its own id; 0 unless type is Limit
    // A rejected order has no effect: status != Accepted implies trades,
    // self_trade_cancelled and resting_qty are all empty or zero.
    // For an accepted order:
    //   qty == sum(trades[i].qty) + resting_qty + dropped
    // where dropped is the unfilled remainder of an Ioc or Market order.

    bool operator==(const SubmitResult&) const = default;
};

struct RestingOrder {
    OrderId id;
    AgentId agent;
    Side side = Side::Buy;
    Price price = 0;
    Qty remaining = 0;  // always >= 1 while the order is in the book

    bool operator==(const RestingOrder&) const = default;
};

struct LevelSummary {
    Price price = 0;
    Qty qty = 0;              // sum of the level's remaining quantities
    std::size_t orders = 0;   // number of resting orders at this price

    bool operator==(const LevelSummary&) const = default;
};

struct BestPrices {
    std::optional<Price> bid;
    std::optional<Price> ask;

    bool operator==(const BestPrices&) const = default;
};

class OrderBook {
public:
    // opening_price is the reference price before any trade (ADR-002). Precondition:
    // within [kMinPriceTicks, kMaxPriceTicks] (Config::validate guarantees it).
    explicit OrderBook(Price opening_price);

    // Not copyable: the id index holds iterators into the levels, and a copy would
    // point into the original. Moving keeps them valid: std::map and std::list move
    // their nodes, so no Level and no RestingOrder is relocated (tested).
    OrderBook(const OrderBook&) = delete;
    OrderBook& operator=(const OrderBook&) = delete;
    OrderBook(OrderBook&&) = default;
    OrderBook& operator=(OrderBook&&) = default;
    ~OrderBook() = default;

    // Matching rule. The incoming order walks the opposite side in priority order
    // (best price first, then time of arrival) while it has quantity left and the
    // resting price crosses its limit: a buy meets asks with price <= limit, a sell
    // meets bids with price >= limit, and a Market order meets any price. For each
    // resting order met on that walk:
    //   - same agent as the incoming order, and that agent is not kNoiseAgent:
    //     the resting order is cancelled whole, its id is appended to
    //     self_trade_cancelled, and the walk continues. The incoming order's
    //     quantity is not reduced (self-trade prevention, spec C12);
    //   - otherwise: a trade for min(both remaining quantities) at the resting
    //     order's price. A partly filled resting order keeps its place in the queue.
    // Resting orders deeper than where the walk stops are untouched. Afterwards a
    // Limit order's remainder rests at the back of its price level (a Limit order
    // never drops quantity); an Ioc or Market remainder is dropped. The book is
    // therefore never crossed.
    // lastTradePrice() becomes the price of the last trade of the walk; self-trade
    // cancels do not change it.
    // A rejected order (status != Accepted) changes nothing.
    // An id may be used again once its order has left the book; keeping ids unique
    // over a run is the engine's job.
    [[nodiscard]] SubmitResult submit(const NewOrder& order);

    // Removes a resting order. Returns its remaining quantity, or nullopt if no order
    // with this id is resting (never existed, already filled, already cancelled);
    // nullopt changes nothing. Ownership is the engine's check, not the book's.
    // [[nodiscard]]: a nullopt on a noise expiry means the engine's tables are stale.
    [[nodiscard]] std::optional<Qty> cancel(OrderId id);

    [[nodiscard]] std::optional<Price> bestBid() const;
    [[nodiscard]] std::optional<Price> bestAsk() const;
    [[nodiscard]] BestPrices best() const;

    // Best bid and ask ignoring every order of `agent` (spec 4.2). A maker prices off
    // this, never off a mid that contains its own quotes. Cost: proportional to the
    // number of the agent's own orders at the top of each side.
    [[nodiscard]] BestPrices bestExcluding(AgentId agent) const;

    // Price of the most recent trade, or nullopt if none yet.
    [[nodiscard]] std::optional<Price> lastTradePrice() const;

    // Mid (bid + ask) / 2 if both sides have orders, else the last trade price,
    // else the opening price (ADR-002). Exact: every value is an integer or a half.
    [[nodiscard]] double referencePrice() const;

    // Up to max_levels price levels of one side, best first.
    [[nodiscard]] std::vector<LevelSummary> depth(Side side, std::size_t max_levels) const;

    // Every resting order of one side in priority order. O(n); for tests, the
    // differential fuzz test and debugging, not for the per-step hot path.
    [[nodiscard]] std::vector<RestingOrder> orders(Side side) const;

    [[nodiscard]] std::optional<RestingOrder> find(OrderId id) const;
    [[nodiscard]] std::size_t orderCount() const;

    // Checks ADR-001's invariants: best bid < best ask; no empty level; every resting
    // order has remaining in [kMinOrderQty, kMaxOrderQty], a price in
    // [kMinPriceTicks, kMaxPriceTicks], and the side and price of the level it sits
    // in; each level's total equals the sum of its orders; the id index and the
    // levels hold exactly the same orders. Returns "" if all hold, else a description
    // of the first violation found. O(n); for tests and debug builds.
    [[nodiscard]] std::string invariantViolation() const;

private:
    struct Level {
        std::list<RestingOrder> orders;  // time priority, front is oldest
        Qty total = 0;                   // sum of orders[i].remaining
    };


    // begin() is the best price on both sides.
    std::map<Price, Level, std::greater<>> bids_;
    std::map<Price, Level, std::less<>> asks_;
    // Id -> the order's node. Its side and price are read from the order itself; the
    // level is found again by price, so a cancel costs one expected-O(1) hash lookup
    // plus O(log L) for L levels on that side (ADR-001 amendment, 2026-11-13).
    std::unordered_map<OrderId, std::list<RestingOrder>::iterator> index_;
    Price opening_price_;
    std::optional<Price> last_trade_price_;
};

}  // namespace equilibrium
