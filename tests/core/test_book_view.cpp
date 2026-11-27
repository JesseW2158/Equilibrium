#include "equilibrium/agent.hpp"

#include <catch2/catch_test_macros.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <span>
#include <type_traits>
#include <vector>

#include "equilibrium/order_book.hpp"
#include "equilibrium/types.hpp"

// BookView is the only window an agent has on the market (ADR-003). These tests check
// that each accessor forwards exactly what the header lists, on a book holding several
// agents' orders, and that the type cannot outlive the agent's turn by being copied.

using equilibrium::AgentId;
using equilibrium::BestPrices;
using equilibrium::BookView;
using equilibrium::LevelSummary;
using equilibrium::NewOrder;
using equilibrium::OrderBook;
using equilibrium::OrderId;
using equilibrium::OrderType;
using equilibrium::Price;
using equilibrium::PublicTrade;
using equilibrium::Qty;
using equilibrium::RestingOrder;
using equilibrium::Side;
using equilibrium::SubmitStatus;

namespace {

void put(OrderBook& book, std::uint64_t id, std::uint32_t agent, Side side, Price price,
         Qty qty) {
    const auto result = book.submit(
        NewOrder{OrderId{id}, AgentId{agent}, side, OrderType::Limit, price, qty});
    REQUIRE(result.status == SubmitStatus::Accepted);
}

// Every resting order of `agent`, in ascending OrderId.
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

// Agents 1, 2 and 3 rest orders; one trade at 101 has happened (agents 4 and 5).
//   bids: 100 (agent 3, 1 share), 99 (agent 1: 5, agent 2: 2), 98 (agent 1: 3)
//   asks: 102 (agent 3, 1 share), 103 (agent 2: 4), 104 (agent 3: 6)
OrderBook makeBook() {
    OrderBook book(100);
    put(book, 20, 5, Side::Sell, 101, 1);
    put(book, 21, 4, Side::Buy, 101, 1);  // trades at 101
    put(book, 1, 1, Side::Buy, 99, 5);
    put(book, 2, 1, Side::Buy, 98, 3);
    put(book, 3, 2, Side::Buy, 99, 2);
    put(book, 4, 2, Side::Sell, 103, 4);
    put(book, 5, 3, Side::Sell, 104, 6);
    put(book, 6, 3, Side::Buy, 100, 1);
    put(book, 7, 3, Side::Sell, 102, 1);
    return book;
}

}  // namespace

static_assert(!std::is_copy_constructible_v<BookView>);
static_assert(!std::is_copy_assignable_v<BookView>);
static_assert(!std::is_move_constructible_v<BookView>);
static_assert(!std::is_move_assignable_v<BookView>);
static_assert(std::is_nothrow_constructible_v<BookView, const OrderBook&, AgentId,
                                              std::int64_t, std::span<const PublicTrade>,
                                              std::span<const RestingOrder>>);

TEST_CASE("BookView: self and step are what the constructor was given", "[book_view]") {
    const OrderBook book(100);
    const BookView view(book, AgentId{7}, 42, {}, {});
    CHECK(view.self() == AgentId{7});
    CHECK(view.step() == 42);
}

TEST_CASE("BookView: best, depth, referencePrice and lastTradePrice forward to the book",
          "[book_view]") {
    const OrderBook book = makeBook();
    const BookView view(book, AgentId{3}, 5, {}, {});

    // Sanity of the fixture itself, so the comparisons below are not all of empty things.
    REQUIRE(book.best() == BestPrices{100, 102});
    REQUIRE(book.lastTradePrice() == std::optional<Price>{101});

    CHECK(view.best() == book.best());
    CHECK(view.referencePrice() == book.referencePrice());
    CHECK(view.referencePrice() == 101.0);  // mid of 100 and 102
    CHECK(view.lastTradePrice() == book.lastTradePrice());
    CHECK(view.lastTradePrice() == std::optional<Price>{101});

    for (const Side side : {Side::Buy, Side::Sell}) {
        for (const std::size_t levels : {std::size_t{0}, std::size_t{1}, std::size_t{2},
                                         std::size_t{3}, std::size_t{10}}) {
            CHECK(view.depth(side, levels) == book.depth(side, levels));
        }
    }
    CHECK(view.depth(Side::Buy, 2) ==
          std::vector<LevelSummary>{{100, 1, 1}, {99, 7, 2}});
    CHECK(view.depth(Side::Sell, 10) ==
          std::vector<LevelSummary>{{102, 1, 1}, {103, 4, 1}, {104, 6, 1}});
}

TEST_CASE("BookView: forwarding on an empty book", "[book_view]") {
    const OrderBook book(250);
    const BookView view(book, AgentId{1}, 1, {}, {});
    CHECK(view.best() == BestPrices{});
    CHECK(view.bestExcludingSelf() == BestPrices{});
    CHECK(view.referencePrice() == 250.0);
    CHECK(!view.lastTradePrice().has_value());
    CHECK(view.depth(Side::Buy, 5).empty());
    CHECK(view.depth(Side::Sell, 5).empty());
}

TEST_CASE("BookView: bestExcludingSelf ignores the viewer's orders and nobody else's",
          "[book_view]") {
    const OrderBook book = makeBook();

    SECTION("agent 3 holds the best bid and the best ask") {
        const BookView view(book, AgentId{3}, 1, {}, {});
        CHECK(view.bestExcludingSelf() == book.bestExcluding(AgentId{3}));
        CHECK(view.bestExcludingSelf() == BestPrices{99, 103});
    }
    SECTION("agent 2 shares the 99 level and holds the 103 ask: the others remain") {
        const BookView view(book, AgentId{2}, 1, {}, {});
        CHECK(view.bestExcludingSelf() == book.bestExcluding(AgentId{2}));
        CHECK(view.bestExcludingSelf() == BestPrices{100, 102});
    }
    SECTION("agent 1 holds no top-of-book order: nothing is excluded") {
        const BookView view(book, AgentId{1}, 1, {}, {});
        CHECK(view.bestExcludingSelf() == BestPrices{100, 102});
        CHECK(view.bestExcludingSelf() == view.best());
    }
    SECTION("an agent with no orders at all sees the whole book") {
        const BookView view(book, AgentId{99}, 1, {}, {});
        CHECK(view.bestExcludingSelf() == view.best());
    }
    SECTION("best() itself keeps the viewer's orders") {
        const BookView view(book, AgentId{3}, 1, {}, {});
        CHECK(view.best() == BestPrices{100, 102});
    }
}

TEST_CASE("BookView: tape and ownOrders return the spans given at construction",
          "[book_view]") {
    const OrderBook book = makeBook();
    const std::vector<PublicTrade> tape{
        {1, 1, 101, 1, Side::Buy},
        {2, 2, 99, 3, Side::Sell},
    };
    const std::vector<RestingOrder> own = ownOrdersOf(book, AgentId{3});
    REQUIRE(own.size() == 3);
    REQUIRE(own[0].id == OrderId{5});
    REQUIRE(own[1].id == OrderId{6});
    REQUIRE(own[2].id == OrderId{7});

    const BookView view(book, AgentId{3}, 2, tape, own);
    CHECK(view.tape().data() == tape.data());
    CHECK(view.tape().size() == 2);
    CHECK(view.tape()[0] == tape[0]);
    CHECK(view.tape()[1] == tape[1]);
    CHECK(view.ownOrders().data() == own.data());
    CHECK(view.ownOrders().size() == 3);
    CHECK(std::ranges::equal(view.ownOrders(), own));
}

TEST_CASE("BookView: empty spans stay empty", "[book_view]") {
    const OrderBook book = makeBook();
    const BookView view(book, AgentId{3}, 2, {}, {});
    CHECK(view.tape().empty());
    CHECK(view.ownOrders().empty());
}

static_assert(std::is_nothrow_constructible_v<BookView, const OrderBook&, AgentId, std::int64_t,
                                              std::span<const PublicTrade>,
                                              std::span<const RestingOrder>,
                                              std::span<const double>>);

TEST_CASE("BookView: preArrivalReferences is empty with the old constructor", "[book_view]") {
    const OrderBook book = makeBook();
    const BookView view(book, AgentId{3}, 2, {}, {});
    CHECK(view.preArrivalReferences().empty());
}

TEST_CASE("BookView: preArrivalReferences returns the span given at construction",
          "[book_view]") {
    const OrderBook book = makeBook();
    const std::vector<double> refs{10000.0, 10000.5, 9999.0};
    const BookView view(book, AgentId{3}, 4, {}, {}, refs);
    CHECK(view.preArrivalReferences().data() == refs.data());
    CHECK(view.preArrivalReferences().size() == 3);
    CHECK(std::ranges::equal(view.preArrivalReferences(), refs));
}
