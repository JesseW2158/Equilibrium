#include "equilibrium/agents/fixed_spread_maker.hpp"

#include <catch2/catch_test_macros.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <deque>
#include <optional>
#include <vector>

#include "equilibrium/agent.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/order_book.hpp"
#include "equilibrium/rng.hpp"
#include "equilibrium/types.hpp"

// FixedSpreadMaker is the baseline every later comparison is made against, so its
// quoting rule must be exactly the one in its header comment (spec 4.6, ADR-001 and
// ADR-007). The hand-computed cases state the arithmetic in comments. The property test
// uses a fixed small seed (not a test seed >= 1,000,000, ADR-006) and checks the safety
// property that matters for every PnL comparison: the maker never takes liquidity.

using equilibrium::AgentAction;
using equilibrium::AgentId;
using equilibrium::BookView;
using equilibrium::FixedSpreadMaker;
using equilibrium::FixedSpreadMakerConfig;
using equilibrium::kMaxPriceTicks;
using equilibrium::NewOrder;
using equilibrium::OrderBook;
using equilibrium::OrderId;
using equilibrium::OrderRequest;
using equilibrium::OrderType;
using equilibrium::Price;
using equilibrium::Qty;
using equilibrium::RestingOrder;
using equilibrium::Rng;
using equilibrium::Side;
using equilibrium::SubmitStatus;

namespace {

const AgentId kMe{9};
const AgentId kRivalA{1};
const AgentId kRivalB{2};
const AgentId kRivalC{3};

// A book plus a counter for fresh order ids.
struct Scenario {
    explicit Scenario(Price opening) : book(opening) {}

    // Rests a Limit order that must neither trade nor be refused. Returns its id.
    OrderId rest(AgentId agent, Side side, Price price, Qty qty = 1) {
        const OrderId id{next_id++};
        const auto result =
            book.submit(NewOrder{id, agent, side, OrderType::Limit, price, qty});
        REQUIRE(result.status == SubmitStatus::Accepted);
        REQUIRE(result.trades.empty());
        REQUIRE(result.resting_qty == qty);
        return id;
    }

    // One trade at `price` between two rivals, leaving the book as it was.
    void tradeAt(Price price) {
        rest(kRivalA, Side::Sell, price);
        const OrderId id{next_id++};
        const auto result =
            book.submit(NewOrder{id, kRivalB, Side::Buy, OrderType::Limit, price, 1});
        REQUIRE(result.status == SubmitStatus::Accepted);
        REQUIRE(result.trades.size() == 1);
        REQUIRE(result.trades.front().price == price);
    }

    OrderBook book;
    std::uint64_t next_id = 1;
};

// Every resting order of `agent`, in ascending OrderId (what the engine passes).
std::vector<RestingOrder> ownOrdersOf(const OrderBook& book, AgentId agent) {
    std::vector<RestingOrder> own;
    for (const Side side : {Side::Buy, Side::Sell}) {
        for (const RestingOrder& order : book.orders(side)) {
            if (order.agent == agent) {
                own.push_back(order);
            }
        }
    }
    std::ranges::sort(own, {}, [](const RestingOrder& o) { return o.id; });
    return own;
}

AgentAction actOn(FixedSpreadMaker& maker, const OrderBook& book, std::int64_t step = 1) {
    const std::vector<RestingOrder> own = ownOrdersOf(book, kMe);
    const BookView view(book, kMe, step, {}, own);
    return maker.act(view);
}

OrderRequest limit(Side side, Price price, Qty qty) {
    return OrderRequest{side, OrderType::Limit, price, qty};
}

FixedSpreadMakerConfig config(std::int64_t half_spread, std::int64_t qty) {
    FixedSpreadMakerConfig c;
    c.half_spread_ticks = half_spread;
    c.quote_qty = qty;
    return c;
}

}  // namespace

TEST_CASE("FixedSpreadMaker: two-sided rival book, integer mid", "[fixed_spread_maker]") {
    // Rivals 98 / 102: c = 100, h = 2 -> bid 98, ask 102. Clamps: min(98, 101) = 98,
    // max(102, 99) = 102.
    Scenario s(100);
    s.rest(kRivalA, Side::Buy, 98);
    s.rest(kRivalB, Side::Sell, 102);
    FixedSpreadMaker maker(config(2, 7));
    const AgentAction action = actOn(maker, s.book);
    CHECK(action.cancels.empty());
    CHECK(action.orders == std::vector<OrderRequest>{limit(Side::Buy, 98, 7),
                                                     limit(Side::Sell, 102, 7)});
}

TEST_CASE("FixedSpreadMaker: two-sided rival book, half-tick mid", "[fixed_spread_maker]") {
    // Rivals 100 / 103: c = 101.5, h = 2 -> floor(99.5) = 99, ceil(103.5) = 104.
    Scenario s(100);
    s.rest(kRivalA, Side::Buy, 100);
    s.rest(kRivalB, Side::Sell, 103);
    FixedSpreadMaker maker(config(2, 3));
    const AgentAction action = actOn(maker, s.book);
    CHECK(action.orders == std::vector<OrderRequest>{limit(Side::Buy, 99, 3),
                                                     limit(Side::Sell, 104, 3)});
}

TEST_CASE("FixedSpreadMaker: half spread of one tick with a half-tick centre",
          "[fixed_spread_maker]") {
    SECTION("rivals 100 / 103: c = 101.5, h = 1 -> floor(100.5) = 100, ceil(102.5) = 103") {
        Scenario s(100);
        s.rest(kRivalA, Side::Buy, 100);
        s.rest(kRivalB, Side::Sell, 103);
        FixedSpreadMaker maker(config(1, 1));
        const AgentAction action = actOn(maker, s.book);
        CHECK(action.orders == std::vector<OrderRequest>{limit(Side::Buy, 100, 1),
                                                         limit(Side::Sell, 103, 1)});
    }
    SECTION("rivals 100 / 101: c = 100.5, h = 1 -> floor(99.5) = 99, ceil(101.5) = 102") {
        Scenario s(100);
        s.rest(kRivalA, Side::Buy, 100);
        s.rest(kRivalB, Side::Sell, 101);
        FixedSpreadMaker maker(config(1, 1));
        const AgentAction action = actOn(maker, s.book);
        CHECK(action.orders == std::vector<OrderRequest>{limit(Side::Buy, 99, 1),
                                                         limit(Side::Sell, 102, 1)});
    }
}

TEST_CASE("FixedSpreadMaker: cancels every own order and prices off the rivals only",
          "[fixed_spread_maker]") {
    // Rivals 90 / 110. The maker's own orders sit inside them at 99 / 101 (and a second
    // bid at 95); they must not move the centre: c = 100, h = 2 -> 98 / 102.
    Scenario s(100);
    s.rest(kRivalA, Side::Buy, 90);
    s.rest(kRivalB, Side::Sell, 110);
    const OrderId own_bid = s.rest(kMe, Side::Buy, 99, 5);
    const OrderId own_ask = s.rest(kMe, Side::Sell, 101, 5);
    const OrderId own_low_bid = s.rest(kMe, Side::Buy, 95, 2);
    REQUIRE(s.book.best().bid == std::optional<Price>{99});
    REQUIRE(s.book.best().ask == std::optional<Price>{101});

    FixedSpreadMaker maker(config(2, 4));
    const AgentAction action = actOn(maker, s.book);
    CHECK(action.cancels == std::vector<OrderId>{own_bid, own_ask, own_low_bid});
    CHECK(action.orders == std::vector<OrderRequest>{limit(Side::Buy, 98, 4),
                                                     limit(Side::Sell, 102, 4)});
}

TEST_CASE("FixedSpreadMaker: with only its own orders in the book, rule 1 does not apply",
          "[fixed_spread_maker]") {
    // No rivals, no trade, no previous centre (a state the engine cannot produce, since
    // the maker has no orders before its first act): bestExcludingSelf() is empty, so
    // the centre falls to rule 4, referencePrice(), which is the book's own mid, 95.5.
    // c = 95.5, h = 2 -> floor(93.5) = 93, ceil(97.5) = 98.
    Scenario s(100);
    const OrderId bid = s.rest(kMe, Side::Buy, 90);
    const OrderId ask = s.rest(kMe, Side::Sell, 101);
    REQUIRE(s.book.referencePrice() == 95.5);

    FixedSpreadMaker maker(config(2, 1));
    const AgentAction action = actOn(maker, s.book);
    CHECK(action.cancels == std::vector<OrderId>{bid, ask});
    CHECK(action.orders == std::vector<OrderRequest>{limit(Side::Buy, 93, 1),
                                                     limit(Side::Sell, 98, 1)});
}

TEST_CASE("FixedSpreadMaker: one-sided book, rival asks only, last trade above them",
          "[fixed_spread_maker]") {
    // Last trade 110, rival asks 105 and 108, no bids. c = 110, h = 2:
    // bid = floor(108) = 108 -> min(108, 105 - 1) = 104; ask = ceil(112) = 112, no rival
    // bid, so no clamp.
    Scenario s(100);
    s.tradeAt(110);
    s.rest(kRivalA, Side::Sell, 105);
    s.rest(kRivalC, Side::Sell, 108);
    REQUIRE(s.book.best().bid == std::nullopt);
    FixedSpreadMaker maker(config(2, 6));
    const AgentAction action = actOn(maker, s.book);
    CHECK(action.orders == std::vector<OrderRequest>{limit(Side::Buy, 104, 6),
                                                     limit(Side::Sell, 112, 6)});
}

TEST_CASE("FixedSpreadMaker: one-sided book, rival bids only, last trade below them",
          "[fixed_spread_maker]") {
    // Last trade 90, rival bids 95 and 92, no asks. c = 90, h = 2:
    // bid = floor(88) = 88, no rival ask, no clamp; ask = ceil(92) = 92 ->
    // max(92, 95 + 1) = 96.
    Scenario s(100);
    s.tradeAt(90);
    s.rest(kRivalA, Side::Buy, 95);
    s.rest(kRivalC, Side::Buy, 92);
    REQUIRE(s.book.best().ask == std::nullopt);
    FixedSpreadMaker maker(config(2, 6));
    const AgentAction action = actOn(maker, s.book);
    CHECK(action.orders == std::vector<OrderRequest>{limit(Side::Buy, 88, 6),
                                                     limit(Side::Sell, 96, 6)});
}

TEST_CASE("FixedSpreadMaker: empty book with a last trade", "[fixed_spread_maker]") {
    // Opening price 100 but last trade 120: c = 120 -> 118 / 122.
    Scenario s(100);
    s.tradeAt(120);
    REQUIRE(s.book.orderCount() == 0);
    FixedSpreadMaker maker(config(2, 2));
    const AgentAction action = actOn(maker, s.book);
    CHECK(action.orders == std::vector<OrderRequest>{limit(Side::Buy, 118, 2),
                                                     limit(Side::Sell, 122, 2)});
}

TEST_CASE("FixedSpreadMaker: empty book, no trade: reference price, then previous centre",
          "[fixed_spread_maker]") {
    FixedSpreadMaker maker(config(2, 2));

    // First step: nothing else exists, so c = referencePrice() = opening price 100.
    const Scenario first(100);
    const AgentAction a1 = actOn(maker, first.book, 1);
    CHECK(a1.orders == std::vector<OrderRequest>{limit(Side::Buy, 98, 2),
                                                 limit(Side::Sell, 102, 2)});

    // A later step on an empty book with no trade: the previous centre (100), not the
    // reference price of this book (opening 500).
    const Scenario second(500);
    const AgentAction a2 = actOn(maker, second.book, 2);
    CHECK(a2.orders == std::vector<OrderRequest>{limit(Side::Buy, 98, 2),
                                                 limit(Side::Sell, 102, 2)});
}

TEST_CASE("FixedSpreadMaker: the centre it used is remembered, whichever rule gave it",
          "[fixed_spread_maker]") {
    FixedSpreadMaker maker(config(2, 1));

    // Step 1: a two-sided rival book 100 / 103 gives c = 101.5.
    Scenario s1(100);
    s1.rest(kRivalA, Side::Buy, 100);
    s1.rest(kRivalB, Side::Sell, 103);
    CHECK(actOn(maker, s1.book, 1).orders ==
          std::vector<OrderRequest>{limit(Side::Buy, 99, 1), limit(Side::Sell, 104, 1)});

    // Step 2: empty book, no trade (opening 500): c = 101.5 again.
    const Scenario s2(500);
    CHECK(actOn(maker, s2.book, 2).orders ==
          std::vector<OrderRequest>{limit(Side::Buy, 99, 1), limit(Side::Sell, 104, 1)});

    // Step 3: a last trade at 200 on an empty book wins over the previous centre.
    Scenario s3(500);
    s3.tradeAt(200);
    CHECK(actOn(maker, s3.book, 3).orders ==
          std::vector<OrderRequest>{limit(Side::Buy, 198, 1), limit(Side::Sell, 202, 1)});

    // Step 4: empty book, no trade: the centre of step 3 (200), not step 2's.
    const Scenario s4(500);
    CHECK(actOn(maker, s4.book, 4).orders ==
          std::vector<OrderRequest>{limit(Side::Buy, 198, 1), limit(Side::Sell, 202, 1)});
}

TEST_CASE("FixedSpreadMaker: a bid below the minimum price is not quoted",
          "[fixed_spread_maker]") {
    SECTION("centre 2, h = 2: bid 0 is not quoted, ask 4 is") {
        const Scenario s(2);
        FixedSpreadMaker maker(config(2, 5));
        const AgentAction action = actOn(maker, s.book);
        CHECK(action.orders == std::vector<OrderRequest>{limit(Side::Sell, 4, 5)});
    }
    SECTION("centre 3, h = 2: bid 1 is the lowest valid price and is quoted") {
        const Scenario s(3);
        FixedSpreadMaker maker(config(2, 5));
        const AgentAction action = actOn(maker, s.book);
        CHECK(action.orders == std::vector<OrderRequest>{limit(Side::Buy, 1, 5),
                                                         limit(Side::Sell, 5, 5)});
    }
    SECTION("rivals 1 / 2: c = 1.5, h = 3: bid floor(-1.5) = -2 is not quoted, ask 5") {
        Scenario s(100);
        s.rest(kRivalA, Side::Buy, 1);
        s.rest(kRivalB, Side::Sell, 2);
        FixedSpreadMaker maker(config(3, 1));
        const AgentAction action = actOn(maker, s.book);
        CHECK(action.orders == std::vector<OrderRequest>{limit(Side::Sell, 5, 1)});
    }
    SECTION("the clamp can push the bid below the minimum: rival ask 1") {
        // Last trade 50, one rival ask at 1: bid = min(48, 1 - 1) = 0, not quoted;
        // ask = ceil(52) = 52, no rival bid.
        Scenario s(100);
        s.tradeAt(50);
        s.rest(kRivalA, Side::Sell, 1);
        FixedSpreadMaker maker(config(2, 1));
        const AgentAction action = actOn(maker, s.book);
        CHECK(action.orders == std::vector<OrderRequest>{limit(Side::Sell, 52, 1)});
    }
}

TEST_CASE("FixedSpreadMaker: an ask above the maximum price is not quoted",
          "[fixed_spread_maker]") {
    SECTION("centre kMax - 1, h = 2: ask kMax + 1 is not quoted, bid kMax - 3 is") {
        const Scenario s(kMaxPriceTicks - 1);
        FixedSpreadMaker maker(config(2, 5));
        const AgentAction action = actOn(maker, s.book);
        CHECK(action.orders ==
              std::vector<OrderRequest>{limit(Side::Buy, kMaxPriceTicks - 3, 5)});
    }
    SECTION("centre kMax - 2, h = 2: ask kMax is the highest valid price and is quoted") {
        const Scenario s(kMaxPriceTicks - 2);
        FixedSpreadMaker maker(config(2, 5));
        const AgentAction action = actOn(maker, s.book);
        CHECK(action.orders == std::vector<OrderRequest>{
                                   limit(Side::Buy, kMaxPriceTicks - 4, 5),
                                   limit(Side::Sell, kMaxPriceTicks, 5)});
    }
    SECTION("centre kMax, h = 1: ask kMax + 1 is not quoted") {
        const Scenario s(kMaxPriceTicks);
        FixedSpreadMaker maker(config(1, 5));
        const AgentAction action = actOn(maker, s.book);
        CHECK(action.orders ==
              std::vector<OrderRequest>{limit(Side::Buy, kMaxPriceTicks - 1, 5)});
    }
    SECTION("the clamp can push the ask above the maximum: rival bid kMax") {
        // Last trade kMax - 10, one rival bid at kMax: ask = max(kMax - 8, kMax + 1) is
        // out of range, not quoted; bid = floor(kMax - 12), no rival ask.
        Scenario s(100);
        s.tradeAt(kMaxPriceTicks - 10);
        s.rest(kRivalA, Side::Buy, kMaxPriceTicks);
        FixedSpreadMaker maker(config(2, 1));
        const AgentAction action = actOn(maker, s.book);
        CHECK(action.orders ==
              std::vector<OrderRequest>{limit(Side::Buy, kMaxPriceTicks - 12, 1)});
    }
}

TEST_CASE("FixedSpreadMaker: onFill changes nothing", "[fixed_spread_maker]") {
    Scenario s(100);
    s.rest(kRivalA, Side::Buy, 98);
    s.rest(kRivalB, Side::Sell, 102);
    FixedSpreadMaker maker(config(2, 7));
    const AgentAction before = actOn(maker, s.book);
    maker.onFill(equilibrium::Fill{});
    maker.onFill(equilibrium::Fill{3, 4, OrderId{5}, Side::Sell, 101, 2, 1, true});
    const AgentAction after = actOn(maker, s.book);
    CHECK(before.orders == after.orders);
}

TEST_CASE("FixedSpreadMaker: property: applied to the book, its quotes never trade",
          "[fixed_spread_maker]") {
    // 20,000 random books from 2-3 rival agents (random limit orders around a base
    // price, so some cross and leave a last trade; sometimes one side is emptied
    // afterwards), plus random resting orders of the maker. Four persistent makers of
    // different widths carry their previous centre from one unrelated book to the next,
    // so the fallback centres are far from the book as often as not. The action is
    // applied as the engine will: cancel each id, then submit each order under the
    // maker's id.
    constexpr std::size_t kIterations = 20'000;
    constexpr std::array<std::int64_t, 4> kHalfSpreads{1, 2, 3, 5};
    constexpr std::array<Price, 5> kBases{100, 100, 100, 3, kMaxPriceTicks - 3};

    Rng rng(20251113);
    std::deque<FixedSpreadMaker> makers;  // an Agent is not movable, so not a vector
    for (const std::int64_t h : kHalfSpreads) {
        makers.emplace_back(config(h, 4));
    }

    const auto randomPrice = [&rng](Price base) {
        const auto offset = static_cast<Price>(rng.uniformInt(21)) - 10;
        return std::clamp<Price>(base + offset, 1, kMaxPriceTicks);
    };
    const auto randomSide = [&rng] {
        return rng.uniformInt(2) == 0 ? Side::Buy : Side::Sell;
    };

    std::size_t both_sides = 0;
    std::size_t bid_only = 0;
    std::size_t ask_only = 0;
    std::size_t one_sided_books = 0;
    std::size_t with_own_orders = 0;

    for (std::size_t it = 0; it < kIterations; ++it) {
        const Price base = kBases[rng.uniformInt(kBases.size())];
        OrderBook book(base);
        std::uint64_t next_id = 1;

        const std::uint64_t rival_orders = rng.uniformInt(13);
        for (std::uint64_t i = 0; i < rival_orders; ++i) {
            const auto agent = AgentId{static_cast<std::uint32_t>(1 + rng.uniformInt(3))};
            const auto result = book.submit(NewOrder{
                OrderId{next_id++}, agent, randomSide(), OrderType::Limit,
                randomPrice(base), static_cast<Qty>(1 + rng.uniformInt(5))});
            REQUIRE(result.status == SubmitStatus::Accepted);
        }
        const std::uint64_t empty_side = rng.uniformInt(4);  // 1: no asks, 2: no bids
        if (empty_side == 1 || empty_side == 2) {
            const Side side = empty_side == 1 ? Side::Sell : Side::Buy;
            for (const RestingOrder& order : book.orders(side)) {
                REQUIRE(book.cancel(order.id).has_value());
            }
            ++one_sided_books;
        }

        const std::uint64_t own_count = rng.uniformInt(4);
        for (std::uint64_t i = 0; i < own_count; ++i) {
            const auto result = book.submit(NewOrder{
                OrderId{next_id++}, kMe, randomSide(), OrderType::Limit, randomPrice(base),
                static_cast<Qty>(1 + rng.uniformInt(5))});
            REQUIRE(result.status == SubmitStatus::Accepted);
        }
        REQUIRE(book.invariantViolation().empty());

        const std::vector<RestingOrder> own = ownOrdersOf(book, kMe);
        if (!own.empty()) {
            ++with_own_orders;
        }
        const BookView view(book, kMe, static_cast<std::int64_t>(it) + 1, {}, own);
        FixedSpreadMaker& maker = makers[rng.uniformInt(makers.size())];
        const AgentAction action = maker.act(view);

        // Every id of its own resting orders is cancelled, and nothing else.
        REQUIRE(action.cancels.size() == own.size());
        for (std::size_t i = 0; i < own.size(); ++i) {
            REQUIRE(action.cancels[i] == own[i].id);
        }
        for (const OrderId id : action.cancels) {
            REQUIRE(book.cancel(id).has_value());
        }
        REQUIRE(ownOrdersOf(book, kMe).empty());

        REQUIRE(action.orders.size() <= 2);
        for (const OrderRequest& request : action.orders) {
            REQUIRE(request.type == OrderType::Limit);
            REQUIRE(request.qty == 4);
            const auto result = book.submit(NewOrder{OrderId{next_id++}, kMe, request.side,
                                                     request.type, request.price,
                                                     request.qty});
            REQUIRE(result.status == SubmitStatus::Accepted);
            REQUIRE(result.trades.empty());
            REQUIRE(result.self_trade_cancelled.empty());
            REQUIRE(result.resting_qty == request.qty);
        }

        if (action.orders.size() == 2) {
            ++both_sides;
            REQUIRE(action.orders[0].side == Side::Buy);
            REQUIRE(action.orders[1].side == Side::Sell);
            REQUIRE(action.orders[0].price < action.orders[1].price);
        } else if (action.orders.size() == 1) {
            (action.orders[0].side == Side::Buy ? bid_only : ask_only) += 1;
        }
        REQUIRE(ownOrdersOf(book, kMe).size() == action.orders.size());
        REQUIRE(book.invariantViolation().empty());
    }

    // The generator reaches every kind of outcome, so a pass is not vacuous.
    CHECK(both_sides > 1000);
    CHECK(bid_only > 0);
    CHECK(ask_only > 0);
    CHECK(one_sided_books > 1000);
    CHECK(with_own_orders > 1000);
}
