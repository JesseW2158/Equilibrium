#include "equilibrium/order_book.hpp"

#include <catch2/catch_test_macros.hpp>

#include <cstddef>
#include <cstdint>
#include <optional>
#include <utility>
#include <vector>

// Unit tests for OrderBook (ADR-001, spec 4.2). Every scenario is hand-computed, so
// each expectation is exact. After every test's operations the book's own invariant
// check must come back empty. Self-trade prevention cases STP1..STP6 assert the full
// SubmitResult and both sides of the book.

using equilibrium::AgentId;
using equilibrium::BestPrices;
using equilibrium::kMaxOrderQty;
using equilibrium::kMaxPriceTicks;
using equilibrium::kNoiseAgent;
using equilibrium::LevelSummary;
using equilibrium::NewOrder;
using equilibrium::OrderBook;
using equilibrium::OrderId;
using equilibrium::OrderType;
using equilibrium::Price;
using equilibrium::Qty;
using equilibrium::RestingOrder;
using equilibrium::Side;
using equilibrium::SubmitResult;
using equilibrium::SubmitStatus;
using equilibrium::Trade;

namespace {

constexpr AgentId kA{1};
constexpr AgentId kB{2};
constexpr AgentId kC{3};
constexpr Price kOpening = 50;

OrderId oid(std::uint64_t value) { return OrderId{value}; }

NewOrder limit(std::uint64_t id, AgentId agent, Side side, Price price, Qty qty) {
    return NewOrder{oid(id), agent, side, OrderType::Limit, price, qty};
}

NewOrder ioc(std::uint64_t id, AgentId agent, Side side, Price price, Qty qty) {
    return NewOrder{oid(id), agent, side, OrderType::Ioc, price, qty};
}

NewOrder market(std::uint64_t id, AgentId agent, Side side, Qty qty, Price price = 0) {
    return NewOrder{oid(id), agent, side, OrderType::Market, price, qty};
}

RestingOrder rest(std::uint64_t id, AgentId agent, Side side, Price price, Qty remaining) {
    return RestingOrder{oid(id), agent, side, price, remaining};
}

Trade trade(std::uint64_t resting_id, AgentId resting_agent, std::uint64_t incoming_id,
            AgentId incoming_agent, Side aggressor, Price price, Qty qty,
            Qty resting_remaining) {
    return Trade{oid(resting_id), resting_agent, oid(incoming_id), incoming_agent,
                 aggressor,       price,         qty,              resting_remaining};
}

SubmitResult result(std::vector<Trade> trades, std::vector<std::uint64_t> cancelled,
                    Qty resting_qty) {
    SubmitResult r;
    r.status = SubmitStatus::Accepted;
    r.trades = std::move(trades);
    for (std::uint64_t id : cancelled) {
        r.self_trade_cancelled.push_back(oid(id));
    }
    r.resting_qty = resting_qty;
    return r;
}

// Submits an order that must be accepted.
SubmitResult submitOk(OrderBook& book, const NewOrder& order) {
    SubmitResult r = book.submit(order);
    REQUIRE(r.status == SubmitStatus::Accepted);
    return r;
}

// A whole-book snapshot, to show that a rejected order or an unknown cancel changed
// nothing.
struct Snapshot {
    std::vector<RestingOrder> bids;
    std::vector<RestingOrder> asks;
    std::optional<Price> last_trade;
    double reference = 0.0;
    std::size_t count = 0;

    bool operator==(const Snapshot&) const = default;
};

Snapshot snapshot(const OrderBook& book) {
    return Snapshot{book.orders(Side::Buy), book.orders(Side::Sell), book.lastTradePrice(),
                    book.referencePrice(), book.orderCount()};
}

// A book with two levels on each side and two orders at the best bid and the
// worst ask:
//   bids: 100: id1 A 10, id2 B 5     99: id3 A 7
//   asks: 101: id4 B 4               102: id5 A 6, id6 B 3
void populate(OrderBook& book) {
    submitOk(book, limit(1, kA, Side::Buy, 100, 10));
    submitOk(book, limit(2, kB, Side::Buy, 100, 5));
    submitOk(book, limit(3, kA, Side::Buy, 99, 7));
    submitOk(book, limit(4, kB, Side::Sell, 101, 4));
    submitOk(book, limit(5, kA, Side::Sell, 102, 6));
    submitOk(book, limit(6, kB, Side::Sell, 102, 3));
}

}  // namespace

// ---------------------------------------------------------------------------------
// Resting and matching
// ---------------------------------------------------------------------------------

TEST_CASE("OrderBook: a limit buy into an empty book rests", "[order_book]") {
    OrderBook book(kOpening);
    const SubmitResult r = book.submit(limit(1, kA, Side::Buy, 100, 10));

    REQUIRE(r == result({}, {}, 10));
    REQUIRE(r.resting_qty == 10);
    REQUIRE(book.bestBid() == std::optional<Price>(100));
    REQUIRE_FALSE(book.bestAsk().has_value());
    REQUIRE(book.orders(Side::Buy) == std::vector<RestingOrder>{rest(1, kA, Side::Buy, 100, 10)});
    REQUIRE(book.orders(Side::Sell).empty());
    REQUIRE_FALSE(book.lastTradePrice().has_value());
    REQUIRE(book.invariantViolation() == "");
}

TEST_CASE("OrderBook: a crossing limit order trades at the resting price", "[order_book]") {
    SECTION("buy limit 105 against an ask at 100") {
        OrderBook book(kOpening);
        submitOk(book, limit(1, kA, Side::Sell, 100, 10));
        const SubmitResult r = book.submit(limit(2, kB, Side::Buy, 105, 10));

        REQUIRE(r == result({trade(1, kA, 2, kB, Side::Buy, 100, 10, 0)}, {}, 0));
        REQUIRE(book.orders(Side::Sell).empty());
        REQUIRE(book.orders(Side::Buy).empty());
        REQUIRE(book.lastTradePrice() == std::optional<Price>(100));
        REQUIRE(book.invariantViolation() == "");
    }
    SECTION("sell limit 95 against a bid at 100") {
        OrderBook book(kOpening);
        submitOk(book, limit(1, kA, Side::Buy, 100, 10));
        const SubmitResult r = book.submit(limit(2, kB, Side::Sell, 95, 10));

        REQUIRE(r == result({trade(1, kA, 2, kB, Side::Sell, 100, 10, 0)}, {}, 0));
        REQUIRE(book.orderCount() == 0);
        REQUIRE(book.lastTradePrice() == std::optional<Price>(100));
        REQUIRE(book.invariantViolation() == "");
    }
}

TEST_CASE("OrderBook: a sweep takes the best price first, then the next level",
          "[order_book]") {
    OrderBook book(kOpening);
    submitOk(book, limit(1, kA, Side::Sell, 102, 4));
    submitOk(book, limit(2, kA, Side::Sell, 100, 3));
    submitOk(book, limit(3, kA, Side::Sell, 101, 5));

    const SubmitResult r = book.submit(limit(4, kB, Side::Buy, 102, 9));

    // 3 @ 100 first, then 5 @ 101, then 1 of the 4 @ 102.
    REQUIRE(r == result({trade(2, kA, 4, kB, Side::Buy, 100, 3, 0),
                         trade(3, kA, 4, kB, Side::Buy, 101, 5, 0),
                         trade(1, kA, 4, kB, Side::Buy, 102, 1, 3)},
                        {}, 0));
    REQUIRE(book.orders(Side::Sell) == std::vector<RestingOrder>{rest(1, kA, Side::Sell, 102, 3)});
    REQUIRE(book.invariantViolation() == "");

    SECTION("the same on the bid side") {
        OrderBook bids(kOpening);
        submitOk(bids, limit(1, kA, Side::Buy, 98, 4));
        submitOk(bids, limit(2, kA, Side::Buy, 100, 3));
        submitOk(bids, limit(3, kA, Side::Buy, 99, 5));

        const SubmitResult s = bids.submit(limit(4, kB, Side::Sell, 98, 9));
        REQUIRE(s == result({trade(2, kA, 4, kB, Side::Sell, 100, 3, 0),
                             trade(3, kA, 4, kB, Side::Sell, 99, 5, 0),
                             trade(1, kA, 4, kB, Side::Sell, 98, 1, 3)},
                            {}, 0));
        REQUIRE(bids.invariantViolation() == "");
    }
}

TEST_CASE("OrderBook: FIFO within a level, and a partly filled order keeps its place",
          "[order_book]") {
    OrderBook book(kOpening);
    submitOk(book, limit(1, kA, Side::Sell, 100, 5));
    submitOk(book, limit(2, kB, Side::Sell, 100, 5));
    submitOk(book, limit(3, kA, Side::Sell, 100, 5));

    // Takes 3 of the first order: it stays at the front with 2 left.
    const SubmitResult first = book.submit(limit(4, kB, Side::Buy, 100, 3));
    REQUIRE(first == result({trade(1, kA, 4, kB, Side::Buy, 100, 3, 2)}, {}, 0));
    REQUIRE(book.orders(Side::Sell) ==
            std::vector<RestingOrder>{rest(1, kA, Side::Sell, 100, 2), rest(2, kB, Side::Sell, 100, 5),
                                      rest(3, kA, Side::Sell, 100, 5)});
    REQUIRE(book.invariantViolation() == "");

    // The next buyer (a third agent) meets the remainder of order 1 first, then order 2.
    const SubmitResult second = book.submit(limit(5, kC, Side::Buy, 100, 4));
    REQUIRE(second == result({trade(1, kA, 5, kC, Side::Buy, 100, 2, 0),
                              trade(2, kB, 5, kC, Side::Buy, 100, 2, 3)},
                             {}, 0));
    REQUIRE(book.orders(Side::Sell) ==
            std::vector<RestingOrder>{rest(2, kB, Side::Sell, 100, 3), rest(3, kA, Side::Sell, 100, 5)});
    REQUIRE(book.invariantViolation() == "");
}

TEST_CASE("OrderBook: the unfilled remainder of a limit order rests at its price",
          "[order_book]") {
    OrderBook book(kOpening);
    submitOk(book, limit(1, kA, Side::Sell, 100, 4));
    submitOk(book, limit(2, kA, Side::Sell, 103, 4));

    const SubmitResult r = book.submit(limit(3, kB, Side::Buy, 101, 10));

    REQUIRE(r == result({trade(1, kA, 3, kB, Side::Buy, 100, 4, 0)}, {}, 6));
    REQUIRE(book.orders(Side::Buy) == std::vector<RestingOrder>{rest(3, kB, Side::Buy, 101, 6)});
    REQUIRE(book.orders(Side::Sell) == std::vector<RestingOrder>{rest(2, kA, Side::Sell, 103, 4)});
    REQUIRE(book.bestBid() == std::optional<Price>(101));
    REQUIRE(book.bestAsk() == std::optional<Price>(103));  // not crossed
    REQUIRE(book.invariantViolation() == "");
}

TEST_CASE("OrderBook: an IOC remainder is dropped", "[order_book]") {
    SECTION("buy") {
        OrderBook book(kOpening);
        submitOk(book, limit(1, kA, Side::Sell, 100, 4));
        const SubmitResult r = book.submit(ioc(2, kB, Side::Buy, 100, 10));

        REQUIRE(r == result({trade(1, kA, 2, kB, Side::Buy, 100, 4, 0)}, {}, 0));
        REQUIRE(r.resting_qty == 0);
        REQUIRE(book.orderCount() == 0);
        REQUIRE_FALSE(book.find(oid(2)).has_value());
        REQUIRE(book.invariantViolation() == "");
    }
    SECTION("sell, nothing to match") {
        OrderBook book(kOpening);
        submitOk(book, limit(1, kA, Side::Buy, 100, 4));
        const SubmitResult r = book.submit(ioc(2, kB, Side::Sell, 105, 10));

        REQUIRE(r == result({}, {}, 0));
        REQUIRE(book.orders(Side::Buy) == std::vector<RestingOrder>{rest(1, kA, Side::Buy, 100, 4)});
        REQUIRE(book.orders(Side::Sell).empty());
        REQUIRE(book.invariantViolation() == "");
    }
}

TEST_CASE("OrderBook: a market order into an empty book is accepted and does nothing",
          "[order_book]") {
    OrderBook book(kOpening);
    const SubmitResult r = book.submit(market(1, kA, Side::Buy, 10));

    REQUIRE(r == result({}, {}, 0));
    REQUIRE(book.orderCount() == 0);
    REQUIRE_FALSE(book.bestBid().has_value());
    REQUIRE_FALSE(book.bestAsk().has_value());
    REQUIRE_FALSE(book.lastTradePrice().has_value());
    REQUIRE(book.invariantViolation() == "");
}

TEST_CASE("OrderBook: a market order sweeps several levels at any price", "[order_book]") {
    OrderBook book(kOpening);
    submitOk(book, limit(1, kA, Side::Sell, 100, 3));
    submitOk(book, limit(2, kA, Side::Sell, 500, 3));
    submitOk(book, limit(3, kA, Side::Sell, 900'000'000, 3));

    const SubmitResult r = book.submit(market(4, kB, Side::Buy, 8));

    REQUIRE(r == result({trade(1, kA, 4, kB, Side::Buy, 100, 3, 0),
                         trade(2, kA, 4, kB, Side::Buy, 500, 3, 0),
                         trade(3, kA, 4, kB, Side::Buy, 900'000'000, 2, 1)},
                        {}, 0));
    REQUIRE(book.orders(Side::Sell) ==
            std::vector<RestingOrder>{rest(3, kA, Side::Sell, 900'000'000, 1)});
    REQUIRE(book.lastTradePrice() == std::optional<Price>(900'000'000));
    REQUIRE(book.invariantViolation() == "");
}

TEST_CASE("OrderBook: a market order's price field is ignored", "[order_book]") {
    SubmitResult expected_result;
    Snapshot expected_book;
    bool first = true;

    for (const Price junk : {Price{0}, Price{-5}, kMaxPriceTicks + 1}) {
        OrderBook book(kOpening);
        submitOk(book, limit(1, kA, Side::Sell, 100, 3));
        submitOk(book, limit(2, kA, Side::Sell, 200, 3));
        submitOk(book, limit(3, kA, Side::Buy, 90, 3));

        const SubmitResult r = book.submit(market(4, kB, Side::Buy, 5, junk));
        REQUIRE(r.status == SubmitStatus::Accepted);
        REQUIRE(r == result({trade(1, kA, 4, kB, Side::Buy, 100, 3, 0),
                             trade(2, kA, 4, kB, Side::Buy, 200, 2, 1)},
                            {}, 0));
        REQUIRE(book.invariantViolation() == "");

        if (first) {
            expected_result = r;
            expected_book = snapshot(book);
            first = false;
        } else {
            REQUIRE(r == expected_result);
            REQUIRE(snapshot(book) == expected_book);
        }
    }
}

// ---------------------------------------------------------------------------------
// Cancel
// ---------------------------------------------------------------------------------

TEST_CASE("OrderBook: cancel of an unknown id changes nothing", "[order_book]") {
    OrderBook book(kOpening);
    populate(book);
    const Snapshot before = snapshot(book);

    REQUIRE_FALSE(book.cancel(oid(999)).has_value());

    REQUIRE(snapshot(book) == before);
    REQUIRE(book.invariantViolation() == "");
}

TEST_CASE("OrderBook: cancel of a resting order returns its remaining quantity",
          "[order_book]") {
    OrderBook book(kOpening);
    populate(book);

    REQUIRE(book.cancel(oid(2)) == std::optional<Qty>(5));
    REQUIRE_FALSE(book.find(oid(2)).has_value());
    REQUIRE(book.orders(Side::Buy) ==
            std::vector<RestingOrder>{rest(1, kA, Side::Buy, 100, 10), rest(3, kA, Side::Buy, 99, 7)});
    REQUIRE(book.orderCount() == 5);
    REQUIRE(book.invariantViolation() == "");

    // Cancelling twice: the second time the order is gone.
    REQUIRE_FALSE(book.cancel(oid(2)).has_value());
    REQUIRE(book.orderCount() == 5);
    REQUIRE(book.invariantViolation() == "");
}

TEST_CASE("OrderBook: cancel after a partial fill returns the reduced quantity",
          "[order_book]") {
    OrderBook book(kOpening);
    submitOk(book, limit(1, kA, Side::Sell, 100, 10));
    submitOk(book, limit(2, kB, Side::Buy, 100, 4));

    REQUIRE(book.cancel(oid(1)) == std::optional<Qty>(6));
    REQUIRE(book.orderCount() == 0);
    REQUIRE(book.invariantViolation() == "");
}

TEST_CASE("OrderBook: cancel of a fully filled order is nullopt", "[order_book]") {
    OrderBook book(kOpening);
    submitOk(book, limit(1, kA, Side::Sell, 100, 10));
    submitOk(book, limit(2, kB, Side::Buy, 100, 10));

    REQUIRE_FALSE(book.cancel(oid(1)).has_value());
    REQUIRE_FALSE(book.cancel(oid(2)).has_value());  // the buy never rested
    REQUIRE(book.invariantViolation() == "");
}

TEST_CASE("OrderBook: a cancel that empties a level removes the level", "[order_book]") {
    OrderBook book(kOpening);
    populate(book);

    SECTION("the level holds one order") {
        REQUIRE(book.cancel(oid(3)) == std::optional<Qty>(7));  // the only order at 99
        REQUIRE(book.depth(Side::Buy, 10) == std::vector<LevelSummary>{{100, 15, 2}});
    }
    SECTION("the level holds two orders") {
        REQUIRE(book.cancel(oid(5)) == std::optional<Qty>(6));
        REQUIRE(book.depth(Side::Sell, 10) == std::vector<LevelSummary>{{101, 4, 1}, {102, 3, 1}});
        REQUIRE(book.cancel(oid(6)) == std::optional<Qty>(3));
        REQUIRE(book.depth(Side::Sell, 10) == std::vector<LevelSummary>{{101, 4, 1}});
    }
    SECTION("the best level, so the best price moves") {
        REQUIRE(book.cancel(oid(4)) == std::optional<Qty>(4));
        REQUIRE(book.bestAsk() == std::optional<Price>(102));
    }
    REQUIRE(book.invariantViolation() == "");
}

// ---------------------------------------------------------------------------------
// Rejections
// ---------------------------------------------------------------------------------

namespace {

// Submits `order` to a populated book and checks it is rejected with `status` and
// that the book is unchanged. The order would cross the book if it were valid.
void requireRejected(const NewOrder& order, SubmitStatus status) {
    OrderBook book(kOpening);
    populate(book);
    const Snapshot before = snapshot(book);

    const SubmitResult r = book.submit(order);

    REQUIRE(r.status == status);
    REQUIRE(r.trades.empty());
    REQUIRE(r.self_trade_cancelled.empty());
    REQUIRE(r.resting_qty == 0);
    REQUIRE(snapshot(book) == before);
    REQUIRE(book.invariantViolation() == "");
}

}  // namespace

TEST_CASE("OrderBook: invalid quantities are rejected", "[order_book]") {
    for (const Qty qty : {Qty{0}, Qty{-1}, kMaxOrderQty + 1}) {
        for (const Side side : {Side::Buy, Side::Sell}) {
            const Price price = side == Side::Buy ? 105 : 95;  // crosses if it were valid
            requireRejected(limit(100, kB, side, price, qty), SubmitStatus::InvalidQuantity);
            requireRejected(ioc(100, kB, side, price, qty), SubmitStatus::InvalidQuantity);
            requireRejected(market(100, kB, side, qty), SubmitStatus::InvalidQuantity);
        }
    }
}

TEST_CASE("OrderBook: invalid limit and IOC prices are rejected", "[order_book]") {
    for (const Price price : {Price{0}, Price{-1}, kMaxPriceTicks + 1}) {
        for (const Side side : {Side::Buy, Side::Sell}) {
            requireRejected(limit(100, kB, side, price, 5), SubmitStatus::InvalidPrice);
            requireRejected(ioc(100, kB, side, price, 5), SubmitStatus::InvalidPrice);
        }
    }
}

TEST_CASE("OrderBook: a duplicate id is rejected for every order type", "[order_book]") {
    // Ids 1..6 are resting in the populated book.
    for (const Side side : {Side::Buy, Side::Sell}) {
        const Price price = side == Side::Buy ? 105 : 95;
        requireRejected(limit(4, kB, side, price, 5), SubmitStatus::DuplicateId);
        requireRejected(ioc(4, kB, side, price, 5), SubmitStatus::DuplicateId);
        requireRejected(market(4, kB, side, 5), SubmitStatus::DuplicateId);
        requireRejected(market(1, kA, side, 5), SubmitStatus::DuplicateId);
    }
}

TEST_CASE("OrderBook: checks run in the documented order", "[order_book]") {
    // Bad quantity, bad price and a duplicate id: the quantity is reported.
    requireRejected(limit(4, kB, Side::Buy, 0, 0), SubmitStatus::InvalidQuantity);
    requireRejected(ioc(4, kB, Side::Sell, kMaxPriceTicks + 1, -1), SubmitStatus::InvalidQuantity);
    // Bad price and a duplicate id: the price is reported.
    requireRejected(limit(4, kB, Side::Buy, 0, 5), SubmitStatus::InvalidPrice);
    requireRejected(ioc(4, kB, Side::Sell, kMaxPriceTicks + 1, 5), SubmitStatus::InvalidPrice);
    // Market has no price to check: bad quantity still wins over the duplicate id.
    requireRejected(market(4, kB, Side::Buy, 0, -5), SubmitStatus::InvalidQuantity);
    requireRejected(market(4, kB, Side::Buy, 5, -5), SubmitStatus::DuplicateId);
}

TEST_CASE("OrderBook: boundary quantities and prices are accepted", "[order_book]") {
    OrderBook book(kOpening);

    REQUIRE(book.submit(limit(1, kA, Side::Buy, 1, 1)).status == SubmitStatus::Accepted);
    REQUIRE(book.submit(limit(2, kA, Side::Buy, 2, kMaxOrderQty)).status == SubmitStatus::Accepted);
    REQUIRE(book.submit(limit(3, kA, Side::Sell, kMaxPriceTicks, 1)).status ==
            SubmitStatus::Accepted);
    REQUIRE(book.submit(limit(4, kA, Side::Sell, kMaxPriceTicks - 1, kMaxOrderQty)).status ==
            SubmitStatus::Accepted);
    REQUIRE(book.orderCount() == 4);
    REQUIRE(book.find(oid(1)) == std::optional<RestingOrder>(rest(1, kA, Side::Buy, 1, 1)));
    REQUIRE(book.find(oid(3)) ==
            std::optional<RestingOrder>(rest(3, kA, Side::Sell, kMaxPriceTicks, 1)));
    REQUIRE(book.invariantViolation() == "");

    // A maximum-size market order and the extreme prices trade exactly.
    const SubmitResult r = book.submit(market(5, kB, Side::Buy, kMaxOrderQty));
    REQUIRE(r == result({trade(4, kA, 5, kB, Side::Buy, kMaxPriceTicks - 1, kMaxOrderQty, 0)}, {}, 0));
    REQUIRE(book.invariantViolation() == "");
}

TEST_CASE("OrderBook: an id may be reused once its order has left the book", "[order_book]") {
    OrderBook book(kOpening);

    SECTION("after a cancel") {
        submitOk(book, limit(1, kA, Side::Buy, 100, 5));
        REQUIRE(book.cancel(oid(1)).has_value());
        REQUIRE(book.submit(limit(1, kB, Side::Sell, 110, 3)).status == SubmitStatus::Accepted);
        REQUIRE(book.orders(Side::Sell) == std::vector<RestingOrder>{rest(1, kB, Side::Sell, 110, 3)});
    }
    SECTION("after a fill") {
        submitOk(book, limit(1, kA, Side::Buy, 100, 5));
        submitOk(book, limit(2, kB, Side::Sell, 100, 5));
        REQUIRE(book.orderCount() == 0);
        REQUIRE(book.submit(limit(1, kA, Side::Buy, 90, 2)).status == SubmitStatus::Accepted);
        REQUIRE(book.submit(limit(2, kB, Side::Sell, 120, 2)).status == SubmitStatus::Accepted);
        REQUIRE(book.orderCount() == 2);
    }
    SECTION("an id of an order that never rested (IOC) is free") {
        submitOk(book, ioc(1, kA, Side::Buy, 100, 5));
        REQUIRE(book.submit(limit(1, kA, Side::Buy, 100, 5)).status == SubmitStatus::Accepted);
    }
    REQUIRE(book.invariantViolation() == "");
}

// ---------------------------------------------------------------------------------
// Reference price and last trade
// ---------------------------------------------------------------------------------

TEST_CASE("OrderBook: referencePrice and lastTradePrice", "[order_book]") {
    OrderBook book(kOpening);

    SECTION("empty book: the opening price") {
        REQUIRE(book.referencePrice() == 50.0);
        REQUIRE_FALSE(book.lastTradePrice().has_value());
    }
    SECTION("one side only, no trade yet: still the opening price") {
        submitOk(book, limit(1, kA, Side::Buy, 100, 5));
        REQUIRE(book.referencePrice() == 50.0);
        REQUIRE_FALSE(book.lastTradePrice().has_value());
    }
    SECTION("one side empty after a trade: the last trade price") {
        submitOk(book, limit(1, kA, Side::Sell, 100, 5));
        submitOk(book, limit(2, kB, Side::Buy, 100, 5));
        REQUIRE(book.orderCount() == 0);
        REQUIRE(book.referencePrice() == 100.0);
        REQUIRE(book.lastTradePrice() == std::optional<Price>(100));

        submitOk(book, limit(3, kB, Side::Buy, 90, 5));  // only a bid: still the last trade
        REQUIRE(book.referencePrice() == 100.0);
    }
    SECTION("both sides: the mid, exactly") {
        submitOk(book, limit(1, kA, Side::Buy, 100, 5));
        submitOk(book, limit(2, kB, Side::Sell, 101, 5));
        REQUIRE(book.referencePrice() == 100.5);
        REQUIRE_FALSE(book.lastTradePrice().has_value());
    }
    SECTION("both sides: the mid near the top of the price range") {
        submitOk(book, limit(1, kA, Side::Buy, 999'999'999, 5));
        submitOk(book, limit(2, kB, Side::Sell, 1'000'000'000, 5));
        REQUIRE(book.referencePrice() == 999'999'999.5);
    }
    SECTION("both sides: the mid wins over the last trade") {
        submitOk(book, limit(1, kA, Side::Sell, 100, 5));
        submitOk(book, limit(2, kB, Side::Buy, 100, 5));
        submitOk(book, limit(3, kA, Side::Buy, 90, 5));
        submitOk(book, limit(4, kB, Side::Sell, 94, 5));
        REQUIRE(book.referencePrice() == 92.0);
        REQUIRE(book.lastTradePrice() == std::optional<Price>(100));
    }
    REQUIRE(book.invariantViolation() == "");
}

TEST_CASE("OrderBook: lastTradePrice after a sweep is the last fill's price", "[order_book]") {
    SECTION("buy sweep, prices rising") {
        OrderBook book(kOpening);
        submitOk(book, limit(1, kA, Side::Sell, 100, 1));
        submitOk(book, limit(2, kA, Side::Sell, 101, 1));
        submitOk(book, limit(3, kA, Side::Sell, 102, 1));
        submitOk(book, market(4, kB, Side::Buy, 3));
        REQUIRE(book.lastTradePrice() == std::optional<Price>(102));
        REQUIRE(book.invariantViolation() == "");
    }
    SECTION("sell sweep, prices falling") {
        OrderBook book(kOpening);
        submitOk(book, limit(1, kA, Side::Buy, 100, 1));
        submitOk(book, limit(2, kA, Side::Buy, 99, 1));
        submitOk(book, limit(3, kA, Side::Buy, 98, 1));
        submitOk(book, limit(4, kB, Side::Sell, 98, 3));
        REQUIRE(book.lastTradePrice() == std::optional<Price>(98));
        REQUIRE(book.invariantViolation() == "");
    }
}

// ---------------------------------------------------------------------------------
// Views
// ---------------------------------------------------------------------------------

TEST_CASE("OrderBook: depth lists levels best first", "[order_book]") {
    OrderBook book(kOpening);
    populate(book);

    SECTION("bids") {
        REQUIRE(book.depth(Side::Buy, 2) == std::vector<LevelSummary>{{100, 15, 2}, {99, 7, 1}});
    }
    SECTION("asks") {
        REQUIRE(book.depth(Side::Sell, 2) == std::vector<LevelSummary>{{101, 4, 1}, {102, 9, 2}});
    }
    SECTION("fewer levels than the side has") {
        REQUIRE(book.depth(Side::Buy, 1) == std::vector<LevelSummary>{{100, 15, 2}});
        REQUIRE(book.depth(Side::Sell, 1) == std::vector<LevelSummary>{{101, 4, 1}});
    }
    SECTION("zero levels") {
        REQUIRE(book.depth(Side::Buy, 0).empty());
        REQUIRE(book.depth(Side::Sell, 0).empty());
    }
    SECTION("more levels than the side has") {
        REQUIRE(book.depth(Side::Buy, 100).size() == 2);
        REQUIRE(book.depth(Side::Sell, 100).size() == 2);
    }
    SECTION("an empty book") {
        OrderBook empty(kOpening);
        REQUIRE(empty.depth(Side::Buy, 5).empty());
    }
    SECTION("a partial fill is reflected in the level") {
        submitOk(book, limit(7, kC, Side::Sell, 100, 12));  // takes 10 + 2 of the bids at 100
        REQUIRE(book.depth(Side::Buy, 1) == std::vector<LevelSummary>{{100, 3, 1}});
    }
    REQUIRE(book.invariantViolation() == "");
}

TEST_CASE("OrderBook: orders, find and orderCount", "[order_book]") {
    OrderBook book(kOpening);
    populate(book);

    // Priority order: best price first, then arrival.
    REQUIRE(book.orders(Side::Buy) ==
            std::vector<RestingOrder>{rest(1, kA, Side::Buy, 100, 10), rest(2, kB, Side::Buy, 100, 5),
                                      rest(3, kA, Side::Buy, 99, 7)});
    REQUIRE(book.orders(Side::Sell) ==
            std::vector<RestingOrder>{rest(4, kB, Side::Sell, 101, 4), rest(5, kA, Side::Sell, 102, 6),
                                      rest(6, kB, Side::Sell, 102, 3)});
    REQUIRE(book.orderCount() == 6);

    REQUIRE(book.find(oid(5)) == std::optional<RestingOrder>(rest(5, kA, Side::Sell, 102, 6)));
    REQUIRE_FALSE(book.find(oid(999)).has_value());

    // Dead ids: cancelled and filled.
    REQUIRE(book.cancel(oid(3)).has_value());
    REQUIRE_FALSE(book.find(oid(3)).has_value());
    submitOk(book, limit(7, kC, Side::Sell, 100, 15));  // fills orders 1 and 2 completely
    REQUIRE(book.orderCount() == 3);
    REQUIRE(book.invariantViolation() == "");
}

TEST_CASE("OrderBook: bestExcluding ignores one agent's orders", "[order_book]") {
    OrderBook book(kOpening);

    SECTION("an agent that has the whole top level: the next level counts") {
        submitOk(book, limit(1, kA, Side::Buy, 100, 5));
        submitOk(book, limit(2, kA, Side::Buy, 100, 5));
        submitOk(book, limit(3, kB, Side::Buy, 99, 5));
        submitOk(book, limit(4, kA, Side::Sell, 101, 5));
        submitOk(book, limit(5, kB, Side::Sell, 102, 5));

        REQUIRE(book.bestExcluding(kA) == BestPrices{99, 102});
        REQUIRE(book.bestExcluding(kB) == BestPrices{100, 101});
        REQUIRE(book.best() == BestPrices{100, 101});
    }
    SECTION("an agent that shares the top level: the level still counts") {
        submitOk(book, limit(1, kA, Side::Buy, 100, 5));
        submitOk(book, limit(2, kB, Side::Buy, 100, 5));
        submitOk(book, limit(3, kB, Side::Sell, 101, 5));
        submitOk(book, limit(4, kA, Side::Sell, 101, 5));

        REQUIRE(book.bestExcluding(kA) == BestPrices{100, 101});
        REQUIRE(book.bestExcluding(kB) == BestPrices{100, 101});
    }
    SECTION("an agent that owns a whole side: that side has no best") {
        submitOk(book, limit(1, kA, Side::Buy, 100, 5));
        submitOk(book, limit(2, kA, Side::Buy, 99, 5));
        submitOk(book, limit(3, kB, Side::Sell, 101, 5));

        const BestPrices excluded = book.bestExcluding(kA);
        REQUIRE_FALSE(excluded.bid.has_value());
        REQUIRE(excluded.ask == std::optional<Price>(101));
    }
    SECTION("the noise agent's orders are ignored when it is the one excluded") {
        submitOk(book, limit(1, kNoiseAgent, Side::Buy, 100, 5));
        submitOk(book, limit(2, kB, Side::Buy, 98, 5));
        submitOk(book, limit(3, kNoiseAgent, Side::Sell, 101, 5));
        submitOk(book, limit(4, kA, Side::Sell, 103, 5));

        REQUIRE(book.bestExcluding(kNoiseAgent) == BestPrices{98, 103});
        REQUIRE(book.bestExcluding(kA) == BestPrices{100, 101});
    }
    SECTION("an agent with no orders gives best()") {
        submitOk(book, limit(1, kA, Side::Buy, 100, 5));
        submitOk(book, limit(2, kA, Side::Sell, 101, 5));

        REQUIRE(book.bestExcluding(kB) == book.best());
        REQUIRE(book.bestExcluding(kNoiseAgent) == book.best());
    }
    SECTION("an empty book") {
        REQUIRE(book.bestExcluding(kA) == BestPrices{});
        REQUIRE(book.best() == BestPrices{});
    }
    REQUIRE(book.invariantViolation() == "");
}

// ---------------------------------------------------------------------------------
// Move
// ---------------------------------------------------------------------------------

namespace {

// Operations on a book that has just been moved into: cancels one that empties a
// level, one that trades, one that rests.
void exerciseMovedBook(OrderBook& book) {
    REQUIRE(book.invariantViolation() == "");
    REQUIRE(book.orderCount() == 6);

    REQUIRE(book.cancel(oid(3)) == std::optional<Qty>(7));  // empties the level at 99
    REQUIRE(book.depth(Side::Buy, 10) == std::vector<LevelSummary>{{100, 15, 2}});
    REQUIRE(book.invariantViolation() == "");

    // Sells 12 into the bids at 100: order 1 (10) fully, order 2 (5) partly.
    const SubmitResult r = book.submit(limit(7, kC, Side::Sell, 100, 12));
    REQUIRE(r == result({trade(1, kA, 7, kC, Side::Sell, 100, 10, 0),
                         trade(2, kB, 7, kC, Side::Sell, 100, 2, 3)},
                        {}, 0));
    REQUIRE(book.lastTradePrice() == std::optional<Price>(100));
    REQUIRE(book.invariantViolation() == "");

    REQUIRE(book.submit(limit(8, kA, Side::Buy, 98, 4)).resting_qty == 4);
    REQUIRE(book.cancel(oid(4)) == std::optional<Qty>(4));  // empties the level at 101
    REQUIRE(book.bestAsk() == std::optional<Price>(102));
    REQUIRE(book.find(oid(8)) == std::optional<RestingOrder>(rest(8, kA, Side::Buy, 98, 4)));
    REQUIRE(book.invariantViolation() == "");
}

}  // namespace

TEST_CASE("OrderBook: a move-constructed book keeps working", "[order_book]") {
    OrderBook original(kOpening);
    populate(original);

    OrderBook moved(std::move(original));
    exerciseMovedBook(moved);
}

TEST_CASE("OrderBook: a move-assigned book keeps working", "[order_book]") {
    OrderBook source(kOpening);
    populate(source);

    OrderBook target(777);
    submitOk(target, limit(100, kA, Side::Buy, 10, 1));  // replaced by the assignment
    target = std::move(source);
    exerciseMovedBook(target);
}

// ---------------------------------------------------------------------------------
// Self-trade prevention (spec C12). Expected results are fixed from the header.
// ---------------------------------------------------------------------------------

TEST_CASE("OrderBook STP1: an own order in front of a rival is cancelled", "[order_book]") {
    OrderBook book(kOpening);
    submitOk(book, limit(1, kA, Side::Sell, 100, 10));
    submitOk(book, limit(2, kB, Side::Sell, 100, 10));

    const SubmitResult r = book.submit(limit(3, kA, Side::Buy, 100, 15));

    REQUIRE(r == result({trade(2, kB, 3, kA, Side::Buy, 100, 10, 0)}, {1}, 5));
    REQUIRE(book.orders(Side::Buy) == std::vector<RestingOrder>{rest(3, kA, Side::Buy, 100, 5)});
    REQUIRE(book.orders(Side::Sell).empty());
    REQUIRE(book.lastTradePrice() == std::optional<Price>(100));
    REQUIRE_FALSE(book.find(oid(1)).has_value());
    REQUIRE(book.invariantViolation() == "");
}

TEST_CASE("OrderBook STP1 mirrored: the sell side", "[order_book]") {
    OrderBook book(kOpening);
    submitOk(book, limit(1, kA, Side::Buy, 100, 10));
    submitOk(book, limit(2, kB, Side::Buy, 100, 10));

    const SubmitResult r = book.submit(limit(3, kA, Side::Sell, 100, 15));

    REQUIRE(r == result({trade(2, kB, 3, kA, Side::Sell, 100, 10, 0)}, {1}, 5));
    REQUIRE(book.orders(Side::Sell) == std::vector<RestingOrder>{rest(3, kA, Side::Sell, 100, 5)});
    REQUIRE(book.orders(Side::Buy).empty());
    REQUIRE(book.lastTradePrice() == std::optional<Price>(100));
    REQUIRE(book.invariantViolation() == "");
}

TEST_CASE("OrderBook STP2: a rival fills the order before the own order is reached",
          "[order_book]") {
    OrderBook book(kOpening);
    submitOk(book, limit(1, kB, Side::Sell, 100, 10));
    submitOk(book, limit(2, kA, Side::Sell, 101, 10));

    const SubmitResult r = book.submit(limit(3, kA, Side::Buy, 101, 10));

    REQUIRE(r == result({trade(1, kB, 3, kA, Side::Buy, 100, 10, 0)}, {}, 0));
    REQUIRE(book.orders(Side::Sell) == std::vector<RestingOrder>{rest(2, kA, Side::Sell, 101, 10)});
    REQUIRE(book.orders(Side::Buy).empty());
    REQUIRE(book.invariantViolation() == "");
}

TEST_CASE("OrderBook STP3: an own order beyond the limit is untouched", "[order_book]") {
    OrderBook book(kOpening);
    submitOk(book, limit(1, kA, Side::Sell, 102, 10));
    submitOk(book, limit(2, kB, Side::Sell, 100, 5));

    const SubmitResult r = book.submit(limit(3, kA, Side::Buy, 101, 10));

    REQUIRE(r == result({trade(2, kB, 3, kA, Side::Buy, 100, 5, 0)}, {}, 5));
    REQUIRE(book.orders(Side::Buy) == std::vector<RestingOrder>{rest(3, kA, Side::Buy, 101, 5)});
    REQUIRE(book.orders(Side::Sell) == std::vector<RestingOrder>{rest(1, kA, Side::Sell, 102, 10)});
    REQUIRE(book.invariantViolation() == "");
}

TEST_CASE("OrderBook STP4: own orders only, then the incoming order rests", "[order_book]") {
    OrderBook book(kOpening);
    submitOk(book, limit(1, kA, Side::Sell, 100, 10));

    const SubmitResult r = book.submit(limit(2, kA, Side::Buy, 100, 4));

    REQUIRE(r == result({}, {1}, 4));
    REQUIRE(book.orders(Side::Buy) == std::vector<RestingOrder>{rest(2, kA, Side::Buy, 100, 4)});
    REQUIRE(book.orders(Side::Sell).empty());
    REQUIRE_FALSE(book.lastTradePrice().has_value());
    REQUIRE(book.invariantViolation() == "");
}

TEST_CASE("OrderBook STP5: the noise agent trades with itself", "[order_book]") {
    OrderBook book(kOpening);
    submitOk(book, limit(1, kNoiseAgent, Side::Sell, 100, 10));

    const SubmitResult r = book.submit(ioc(2, kNoiseAgent, Side::Buy, 100, 4));

    REQUIRE(r == result({trade(1, kNoiseAgent, 2, kNoiseAgent, Side::Buy, 100, 4, 6)}, {}, 0));
    REQUIRE(book.orders(Side::Sell) ==
            std::vector<RestingOrder>{rest(1, kNoiseAgent, Side::Sell, 100, 6)});
    REQUIRE(book.orders(Side::Buy).empty());
    REQUIRE(book.invariantViolation() == "");
}

TEST_CASE("OrderBook STP6: a market order that meets only own orders", "[order_book]") {
    OrderBook book(kOpening);
    submitOk(book, limit(1, kA, Side::Sell, 100, 5));
    submitOk(book, limit(2, kA, Side::Sell, 101, 5));

    const SubmitResult r = book.submit(market(3, kA, Side::Buy, 3));

    REQUIRE(r == result({}, {1, 2}, 0));
    REQUIRE(book.orders(Side::Sell).empty());
    REQUIRE(book.orders(Side::Buy).empty());
    REQUIRE(book.invariantViolation() == "");
}

// ---------------------------------------------------------------------------------
// The four cases from the original brief (spec section 7, Phase 1), named by the user
// on 2026-11-13. Case 3 is "a sweep takes the best price first, then the next level"
// above; the other three are here.
// ---------------------------------------------------------------------------------

TEST_CASE("OrderBook brief case 1: a buy below the best ask rests without matching",
          "[order_book]") {
    OrderBook book(kOpening);
    submitOk(book, limit(1, kA, Side::Sell, 101, 10));

    const SubmitResult r = book.submit(limit(2, kB, Side::Buy, 100, 10));

    REQUIRE(r == result({}, {}, 10));
    REQUIRE(book.best() == BestPrices{100, 101});
    REQUIRE(book.orders(Side::Sell) == std::vector<RestingOrder>{rest(1, kA, Side::Sell, 101, 10)});
    REQUIRE(book.orders(Side::Buy) == std::vector<RestingOrder>{rest(2, kB, Side::Buy, 100, 10)});
    REQUIRE_FALSE(book.lastTradePrice().has_value());
    REQUIRE(book.invariantViolation() == "");
}

TEST_CASE("OrderBook brief case 2: a buy at or above the best ask matches and decrements "
          "the resting order",
          "[order_book]") {
    // The buy is smaller than the resting ask, so the ask stays with 6 left, at the
    // front of its level, and the trade is at the ask's price either way.
    for (const Price buy_price : {Price{100}, Price{103}}) {
        CAPTURE(buy_price);
        OrderBook book(kOpening);
        submitOk(book, limit(1, kA, Side::Sell, 100, 10));
        submitOk(book, limit(2, kC, Side::Sell, 100, 5));

        const SubmitResult r = book.submit(limit(3, kB, Side::Buy, buy_price, 4));

        REQUIRE(r == result({trade(1, kA, 3, kB, Side::Buy, 100, 4, 6)}, {}, 0));
        REQUIRE(book.orders(Side::Sell) ==
                std::vector<RestingOrder>{rest(1, kA, Side::Sell, 100, 6),
                                          rest(2, kC, Side::Sell, 100, 5)});
        REQUIRE(book.depth(Side::Sell, 1) == std::vector<LevelSummary>{{100, 11, 2}});
        REQUIRE(book.orders(Side::Buy).empty());
        REQUIRE(book.invariantViolation() == "");
    }
}

TEST_CASE("OrderBook brief case 4: cancel removes the right order and leaves the others at "
          "the same price in place",
          "[order_book]") {
    OrderBook book(kOpening);
    submitOk(book, limit(1, kA, Side::Sell, 100, 5));
    submitOk(book, limit(2, kB, Side::Sell, 100, 7));
    submitOk(book, limit(3, kC, Side::Sell, 100, 9));

    REQUIRE(book.cancel(oid(2)) == std::optional<Qty>(7));
    REQUIRE(book.orders(Side::Sell) ==
            std::vector<RestingOrder>{rest(1, kA, Side::Sell, 100, 5),
                                      rest(3, kC, Side::Sell, 100, 9)});
    REQUIRE(book.depth(Side::Sell, 1) == std::vector<LevelSummary>{{100, 14, 2}});
    REQUIRE(book.invariantViolation() == "");

    // The survivors keep their time priority: a buy for 6 meets order 1, then order 3.
    const SubmitResult r = book.submit(limit(4, kB, Side::Buy, 100, 6));
    REQUIRE(r == result({trade(1, kA, 4, kB, Side::Buy, 100, 5, 0),
                         trade(3, kC, 4, kB, Side::Buy, 100, 1, 8)},
                        {}, 0));
    REQUIRE(book.invariantViolation() == "");
}
