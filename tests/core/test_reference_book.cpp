#include "book_fuzz.hpp"
#include "reference_book.hpp"

#include <catch2/catch_test_macros.hpp>

#include <cstddef>
#include <cstdint>
#include <functional>
#include <limits>
#include <optional>
#include <string>
#include <vector>

// Tests of the reference book itself and of the differential harness.
//
// The reference book is the oracle of the differential fuzz test, so it is checked
// three ways: by hand-computed cases from the header's rules (this file, first
// half), by running the harness with a clean reference on both sides (it must not
// report a mismatch, and the generator must reach every situation we care about),
// and by mutation: each deliberate defect in ReferenceBugs must be caught by the
// harness within the first 5% of the default tier's streams (second half).

using namespace equilibrium;
using namespace equilibrium::fuzz;

namespace {

constexpr AgentId kA{1};
constexpr AgentId kB{2};
constexpr AgentId kC{3};

NewOrder order(std::uint64_t id, AgentId agent, Side side, OrderType type, Price price, Qty qty) {
    return NewOrder{OrderId{id}, agent, side, type, price, qty};
}

NewOrder limit(std::uint64_t id, AgentId agent, Side side, Price price, Qty qty) {
    return order(id, agent, side, OrderType::Limit, price, qty);
}

NewOrder ioc(std::uint64_t id, AgentId agent, Side side, Price price, Qty qty) {
    return order(id, agent, side, OrderType::Ioc, price, qty);
}

NewOrder market(std::uint64_t id, AgentId agent, Side side, Qty qty, Price ignored_price = 0) {
    return order(id, agent, side, OrderType::Market, ignored_price, qty);
}

Trade trade(std::uint64_t resting_id, AgentId resting_agent, std::uint64_t incoming_id,
            AgentId incoming_agent, Side aggressor, Price price, Qty qty, Qty resting_remaining) {
    return Trade{OrderId{resting_id}, resting_agent, OrderId{incoming_id}, incoming_agent,
                 aggressor,           price,         qty,                  resting_remaining};
}

RestingOrder resting(std::uint64_t id, AgentId agent, Side side, Price price, Qty remaining) {
    return RestingOrder{OrderId{id}, agent, side, price, remaining};
}

using Orders = std::vector<RestingOrder>;
using Trades = std::vector<Trade>;
using Ids = std::vector<OrderId>;

}  // namespace

TEST_CASE("reference book: self-trade prevention hand cases", "[reference_book]") {
    ReferenceBook book(100);

    SECTION("STP1: own order met first is cancelled, walk continues to another agent") {
        REQUIRE(book.submit(limit(1, kA, Side::Sell, 100, 10)).status == SubmitStatus::Accepted);
        REQUIRE(book.submit(limit(2, kB, Side::Sell, 100, 10)).status == SubmitStatus::Accepted);
        const SubmitResult r = book.submit(limit(3, kA, Side::Buy, 100, 15));
        CHECK(r.status == SubmitStatus::Accepted);
        CHECK(r.trades == Trades{trade(2, kB, 3, kA, Side::Buy, 100, 10, 0)});
        CHECK(r.self_trade_cancelled == Ids{OrderId{1}});
        CHECK(r.resting_qty == 5);
        CHECK(book.orders(Side::Buy) == Orders{resting(3, kA, Side::Buy, 100, 5)});
        CHECK(book.orders(Side::Sell).empty());
        CHECK(book.lastTradePrice() == std::optional<Price>(100));
    }

    SECTION("STP2: a rival fills the order before the own order is reached") {
        REQUIRE(book.submit(limit(1, kB, Side::Sell, 100, 10)).status == SubmitStatus::Accepted);
        REQUIRE(book.submit(limit(2, kA, Side::Sell, 101, 10)).status == SubmitStatus::Accepted);
        const SubmitResult r = book.submit(limit(3, kA, Side::Buy, 101, 10));
        CHECK(r.trades == Trades{trade(1, kB, 3, kA, Side::Buy, 100, 10, 0)});
        CHECK(r.self_trade_cancelled.empty());
        CHECK(r.resting_qty == 0);
        CHECK(book.orders(Side::Sell) == Orders{resting(2, kA, Side::Sell, 101, 10)});
        CHECK(book.orders(Side::Buy).empty());
    }

    SECTION("STP3: an own order beyond the limit is untouched") {
        REQUIRE(book.submit(limit(1, kA, Side::Sell, 102, 10)).status == SubmitStatus::Accepted);
        REQUIRE(book.submit(limit(2, kB, Side::Sell, 100, 5)).status == SubmitStatus::Accepted);
        const SubmitResult r = book.submit(limit(3, kA, Side::Buy, 101, 10));
        CHECK(r.trades == Trades{trade(2, kB, 3, kA, Side::Buy, 100, 5, 0)});
        CHECK(r.self_trade_cancelled.empty());
        CHECK(r.resting_qty == 5);
        CHECK(book.orders(Side::Buy) == Orders{resting(3, kA, Side::Buy, 101, 5)});
        CHECK(book.orders(Side::Sell) == Orders{resting(1, kA, Side::Sell, 102, 10)});
    }

    SECTION("STP4: a self-trade cancel does not reduce the incoming quantity") {
        REQUIRE(book.submit(limit(1, kA, Side::Sell, 100, 10)).status == SubmitStatus::Accepted);
        const SubmitResult r = book.submit(limit(2, kA, Side::Buy, 100, 4));
        CHECK(r.trades.empty());
        CHECK(r.self_trade_cancelled == Ids{OrderId{1}});
        CHECK(r.resting_qty == 4);
        CHECK(book.lastTradePrice() == std::nullopt);
    }

    SECTION("STP5: the noise agent trades with itself") {
        REQUIRE(book.submit(limit(1, kNoiseAgent, Side::Sell, 100, 10)).status ==
                SubmitStatus::Accepted);
        const SubmitResult r = book.submit(ioc(2, kNoiseAgent, Side::Buy, 100, 4));
        CHECK(r.trades == Trades{trade(1, kNoiseAgent, 2, kNoiseAgent, Side::Buy, 100, 4, 6)});
        CHECK(r.self_trade_cancelled.empty());
        CHECK(r.resting_qty == 0);
    }

    SECTION("STP6: a market order meets, and cancels, every crossable own order") {
        REQUIRE(book.submit(limit(1, kA, Side::Sell, 100, 5)).status == SubmitStatus::Accepted);
        REQUIRE(book.submit(limit(2, kA, Side::Sell, 101, 5)).status == SubmitStatus::Accepted);
        const SubmitResult r = book.submit(market(3, kA, Side::Buy, 3));
        CHECK(r.trades.empty());
        CHECK(r.self_trade_cancelled == Ids{OrderId{1}, OrderId{2}});
        CHECK(r.resting_qty == 0);
        CHECK(book.orders(Side::Buy).empty());
        CHECK(book.orders(Side::Sell).empty());
    }
}

TEST_CASE("reference book: referencePrice is exact", "[reference_book]") {
    SECTION("no trade and one side only: the opening price") {
        ReferenceBook book(123);
        CHECK(book.referencePrice() == 123.0);
        REQUIRE(book.submit(limit(1, kA, Side::Buy, 50, 1)).status == SubmitStatus::Accepted);
        CHECK(book.referencePrice() == 123.0);
    }
    SECTION("mid of a one-tick spread is a half") {
        ReferenceBook book(1);
        REQUIRE(book.submit(limit(1, kA, Side::Buy, 100, 1)).status == SubmitStatus::Accepted);
        REQUIRE(book.submit(limit(2, kB, Side::Sell, 101, 1)).status == SubmitStatus::Accepted);
        CHECK(book.referencePrice() == 100.5);
    }
    SECTION("mid near the largest price keeps its half exactly") {
        ReferenceBook book(1);
        REQUIRE(book.submit(limit(1, kA, Side::Buy, 999'999'999, 1)).status ==
                SubmitStatus::Accepted);
        REQUIRE(book.submit(limit(2, kB, Side::Sell, 1'000'000'000, 1)).status ==
                SubmitStatus::Accepted);
        CHECK(book.referencePrice() == 999'999'999.5);
    }
    SECTION("one side only: the last trade price") {
        ReferenceBook book(1);
        REQUIRE(book.submit(limit(1, kA, Side::Sell, 70, 2)).status == SubmitStatus::Accepted);
        REQUIRE(book.submit(market(2, kB, Side::Buy, 1)).status == SubmitStatus::Accepted);
        CHECK(book.referencePrice() == 70.0);  // ask 70 remains, no bid: last trade
        REQUIRE(book.submit(limit(3, kC, Side::Buy, 60, 1)).status == SubmitStatus::Accepted);
        CHECK(book.referencePrice() == 65.0);  // both sides: the mid wins over the trade
    }
}

TEST_CASE("reference book: matching walk, priority and last trade price", "[reference_book]") {
    ReferenceBook book(100);

    SECTION("a sweep trades at each resting price, best first, and rests the remainder") {
        REQUIRE(book.submit(limit(1, kA, Side::Sell, 102, 10)).status == SubmitStatus::Accepted);
        REQUIRE(book.submit(limit(2, kA, Side::Sell, 100, 10)).status == SubmitStatus::Accepted);
        REQUIRE(book.submit(limit(3, kA, Side::Sell, 101, 10)).status == SubmitStatus::Accepted);
        const SubmitResult r = book.submit(limit(4, kB, Side::Buy, 101, 25));
        CHECK(r.trades == Trades{trade(2, kA, 4, kB, Side::Buy, 100, 10, 0),
                                 trade(3, kA, 4, kB, Side::Buy, 101, 10, 0)});
        CHECK(r.resting_qty == 5);
        CHECK(book.lastTradePrice() == std::optional<Price>(101));  // last fill of the walk
        CHECK(book.orders(Side::Sell) == Orders{resting(1, kA, Side::Sell, 102, 10)});
        CHECK(book.orders(Side::Buy) == Orders{resting(4, kB, Side::Buy, 101, 5)});
    }

    SECTION("time priority within a level, and a partly filled order keeps its place") {
        REQUIRE(book.submit(limit(1, kA, Side::Sell, 100, 5)).status == SubmitStatus::Accepted);
        REQUIRE(book.submit(limit(2, kB, Side::Sell, 100, 5)).status == SubmitStatus::Accepted);
        SubmitResult r = book.submit(ioc(3, kC, Side::Buy, 100, 3));
        CHECK(r.trades == Trades{trade(1, kA, 3, kC, Side::Buy, 100, 3, 2)});
        r = book.submit(ioc(4, kC, Side::Buy, 100, 3));
        CHECK(r.trades == Trades{trade(1, kA, 4, kC, Side::Buy, 100, 2, 0),
                                 trade(2, kB, 4, kC, Side::Buy, 100, 1, 4)});
        CHECK(book.orders(Side::Sell) == Orders{resting(2, kB, Side::Sell, 100, 4)});
    }

    SECTION("trades are at the resting price, not the incoming limit") {
        REQUIRE(book.submit(limit(1, kA, Side::Buy, 100, 5)).status == SubmitStatus::Accepted);
        const SubmitResult r = book.submit(limit(2, kB, Side::Sell, 90, 5));
        CHECK(r.trades == Trades{trade(1, kA, 2, kB, Side::Sell, 100, 5, 0)});
    }

    SECTION("an Ioc remainder is dropped, a Limit remainder rests") {
        REQUIRE(book.submit(limit(1, kA, Side::Sell, 100, 5)).status == SubmitStatus::Accepted);
        SubmitResult r = book.submit(ioc(2, kB, Side::Buy, 100, 8));
        CHECK(r.trades == Trades{trade(1, kA, 2, kB, Side::Buy, 100, 5, 0)});
        CHECK(r.resting_qty == 0);
        CHECK(book.orders(Side::Buy).empty());
        r = book.submit(limit(3, kB, Side::Buy, 100, 8));
        CHECK(r.trades.empty());
        CHECK(r.resting_qty == 8);
    }

    SECTION("a market order ignores its price field and meets any price") {
        REQUIRE(book.submit(limit(1, kA, Side::Sell, 500, 5)).status == SubmitStatus::Accepted);
        const SubmitResult r = book.submit(market(2, kB, Side::Buy, 5, /*ignored_price=*/-7));
        CHECK(r.status == SubmitStatus::Accepted);
        CHECK(r.trades == Trades{trade(1, kA, 2, kB, Side::Buy, 500, 5, 0)});
    }

    SECTION("a market order into an empty side changes nothing") {
        const SubmitResult r = book.submit(market(1, kA, Side::Sell, 5));
        CHECK(r.status == SubmitStatus::Accepted);
        CHECK(r.trades.empty());
        CHECK(r.resting_qty == 0);
        CHECK(book.orderCount() == 0);
        CHECK(book.lastTradePrice() == std::nullopt);
    }
}

TEST_CASE("reference book: validation, cancel and bestExcluding", "[reference_book]") {
    ReferenceBook book(100);

    SECTION("validation order: quantity, then price (not for Market), then duplicate id") {
        REQUIRE(book.submit(limit(1, kA, Side::Buy, 100, 5)).status == SubmitStatus::Accepted);
        CHECK(book.submit(limit(2, kA, Side::Buy, 0, 0)).status == SubmitStatus::InvalidQuantity);
        CHECK(book.submit(limit(2, kA, Side::Buy, 0, kMaxOrderQty + 1)).status ==
              SubmitStatus::InvalidQuantity);
        CHECK(book.submit(limit(2, kA, Side::Buy, 0, 1)).status == SubmitStatus::InvalidPrice);
        CHECK(book.submit(ioc(2, kA, Side::Buy, kMaxPriceTicks + 1, 1)).status ==
              SubmitStatus::InvalidPrice);
        CHECK(book.submit(limit(1, kA, Side::Buy, 0, 1)).status == SubmitStatus::InvalidPrice);
        CHECK(book.submit(limit(1, kA, Side::Buy, 50, 0)).status == SubmitStatus::InvalidQuantity);
        CHECK(book.submit(limit(1, kA, Side::Buy, 50, 1)).status == SubmitStatus::DuplicateId);
        CHECK(book.submit(ioc(1, kB, Side::Sell, 100, 1)).status == SubmitStatus::DuplicateId);
        CHECK(book.submit(market(1, kB, Side::Sell, 1)).status == SubmitStatus::DuplicateId);
        // Market ignores its price: 0 and a huge value are fine.
        CHECK(book.submit(market(3, kB, Side::Buy, 1, 0)).status == SubmitStatus::Accepted);
        CHECK(book.submit(market(4, kB, Side::Buy, 1, std::numeric_limits<Price>::min())).status ==
              SubmitStatus::Accepted);
        // Valid extremes are accepted.
        CHECK(book.submit(limit(5, kB, Side::Sell, kMaxPriceTicks, kMaxOrderQty)).status ==
              SubmitStatus::Accepted);
        CHECK(book.submit(limit(6, kB, Side::Buy, kMinPriceTicks, kMinOrderQty)).status ==
              SubmitStatus::Accepted);
    }

    SECTION("a rejected order has no effect") {
        REQUIRE(book.submit(limit(1, kA, Side::Sell, 100, 5)).status == SubmitStatus::Accepted);
        const SubmitResult r = book.submit(limit(1, kB, Side::Buy, 100, 5));  // duplicate id
        CHECK(r.status == SubmitStatus::DuplicateId);
        CHECK(r.trades.empty());
        CHECK(r.self_trade_cancelled.empty());
        CHECK(r.resting_qty == 0);
        CHECK(book.orders(Side::Sell) == Orders{resting(1, kA, Side::Sell, 100, 5)});
        CHECK(book.lastTradePrice() == std::nullopt);
    }

    SECTION("an id may be reused once its order has left the book") {
        REQUIRE(book.submit(limit(1, kA, Side::Sell, 100, 5)).status == SubmitStatus::Accepted);
        REQUIRE(book.submit(market(2, kB, Side::Buy, 5)).trades.size() == 1);
        CHECK(book.submit(limit(1, kA, Side::Sell, 101, 5)).status == SubmitStatus::Accepted);
        REQUIRE(book.cancel(OrderId{1}).has_value());
        CHECK(book.submit(limit(1, kA, Side::Sell, 102, 5)).status == SubmitStatus::Accepted);
    }

    SECTION("cancel returns the remaining quantity, and nullopt when nothing rests") {
        REQUIRE(book.submit(limit(1, kA, Side::Sell, 100, 10)).status == SubmitStatus::Accepted);
        REQUIRE(book.submit(ioc(2, kB, Side::Buy, 100, 4)).trades.size() == 1);
        CHECK(book.cancel(OrderId{1}) == std::optional<Qty>(6));
        CHECK(book.cancel(OrderId{1}) == std::nullopt);  // already cancelled
        CHECK(book.cancel(OrderId{2}) == std::nullopt);  // Ioc never rested
        CHECK(book.cancel(OrderId{99}) == std::nullopt);  // never existed
        CHECK(book.orderCount() == 0);
    }

    SECTION("bestExcluding skips one agent's orders but not the rest of the level") {
        REQUIRE(book.submit(limit(1, kA, Side::Buy, 100, 5)).status == SubmitStatus::Accepted);
        REQUIRE(book.submit(limit(2, kB, Side::Buy, 100, 5)).status == SubmitStatus::Accepted);
        REQUIRE(book.submit(limit(3, kA, Side::Buy, 99, 5)).status == SubmitStatus::Accepted);
        REQUIRE(book.submit(limit(4, kA, Side::Sell, 105, 5)).status == SubmitStatus::Accepted);
        REQUIRE(book.submit(limit(5, kB, Side::Sell, 106, 5)).status == SubmitStatus::Accepted);
        CHECK(book.best() == BestPrices{100, 105});
        // B shares the bid level with A, so excluding A leaves 100; the ask moves to B's 106.
        CHECK(book.bestExcluding(kA) == BestPrices{100, 106});
        CHECK(book.bestExcluding(kB) == BestPrices{100, 105});
        CHECK(book.bestExcluding(kC) == BestPrices{100, 105});
        CHECK(book.bestExcluding(kNoiseAgent) == BestPrices{100, 105});
    }

    SECTION("depth groups by price, best first, and truncates") {
        REQUIRE(book.submit(limit(1, kA, Side::Buy, 100, 5)).status == SubmitStatus::Accepted);
        REQUIRE(book.submit(limit(2, kB, Side::Buy, 100, 7)).status == SubmitStatus::Accepted);
        REQUIRE(book.submit(limit(3, kA, Side::Buy, 98, 1)).status == SubmitStatus::Accepted);
        REQUIRE(book.submit(ioc(4, kC, Side::Sell, 100, 2)).trades.size() == 1);
        const std::vector<LevelSummary> expected_all{{100, 10, 2}, {98, 1, 1}};
        CHECK(book.depth(Side::Buy, 10) == expected_all);
        CHECK(book.depth(Side::Buy, 1) == std::vector<LevelSummary>{{100, 10, 2}});
        CHECK(book.depth(Side::Buy, 0).empty());
        CHECK(book.depth(Side::Sell, 3).empty());
    }
}

// ---------------------------------------------------------------------------------
// Harness sanity and mutation tests.
// ---------------------------------------------------------------------------------

namespace {

ReferenceBook makeClean(Price opening) {
    return ReferenceBook(opening);
}

std::function<ReferenceBook(Price)> makeWithBugs(ReferenceBugs bugs) {
    return [bugs](Price opening) { return ReferenceBook(opening, bugs); };
}

struct NamedBug {
    const char* name;
    ReferenceBugs bugs;
};

struct BugFlag {
    const char* name;
    bool ReferenceBugs::* flag;
};

// A fixed table and one reserve(): g++ 13 at -O3 reported a false
// -Wstringop-overflow on a vector grown by push_back inside a lambda.
std::vector<NamedBug> allBugs() {
    static constexpr BugFlag kFlags[] = {
        {"lifo_within_level", &ReferenceBugs::lifo_within_level},
        {"strict_cross", &ReferenceBugs::strict_cross},
        {"trade_at_incoming_price", &ReferenceBugs::trade_at_incoming_price},
        {"stp_off", &ReferenceBugs::stp_off},
        {"stp_on_noise", &ReferenceBugs::stp_on_noise},
        {"stp_past_exhaustion", &ReferenceBugs::stp_past_exhaustion},
        {"stp_consumes_qty", &ReferenceBugs::stp_consumes_qty},
        {"ioc_rests", &ReferenceBugs::ioc_rests},
        {"partial_fill_loses_priority", &ReferenceBugs::partial_fill_loses_priority},
        {"best_excluding_drops_level", &ReferenceBugs::best_excluding_drops_level},
        {"market_honours_price", &ReferenceBugs::market_honours_price},
        {"last_trade_from_first_fill", &ReferenceBugs::last_trade_from_first_fill},
        {"depth_uses_original_qty", &ReferenceBugs::depth_uses_original_qty},
    };
    std::vector<NamedBug> all;
    all.reserve(std::size(kFlags));
    for (const BugFlag& entry : kFlags) {
        ReferenceBugs bugs;
        bugs.*(entry.flag) = true;
        all.push_back(NamedBug{entry.name, bugs});
    }
    return all;
}

}  // namespace

TEST_CASE("harness: a clean reference on both sides passes the default tier and covers it",
          "[reference_book][slow]") {
    const TierOutcome out = runTier<ReferenceBook, ReferenceBook>(
        defaultTier(), kDefaultFirstSeed, kAllStreams, makeClean, makeClean);
    INFO(out.message);
    REQUIRE(out.ok);
    CHECK(out.operations == 1000 * 200 + 50 * 2000);

    // The minimums are fixed in book_fuzz.cpp (defaultTierMinimums), written before the
    // first run. A shortfall means the generator does not reach a situation; the fix is
    // the generator, never the minimum.
    const std::string shortfalls = coverageShortfalls(out.coverage, defaultTierMinimums());
    INFO(shortfalls);
    CHECK(shortfalls.empty());
    WARN(describe(out.coverage));
}

TEST_CASE("harness: every deliberate reference defect is caught within 5% of the tier",
          "[reference_book]") {
    // 5% of the default tier's 1050 streams, rounded down.
    constexpr std::size_t kFirstFivePercent = 52;
    static_assert(kFirstFivePercent == (1000 + 50) / 20);

    const std::vector<NamedBug> bugs = allBugs();
    REQUIRE(bugs.size() == 13);
    for (const NamedBug& bug : bugs) {
        const TierOutcome out = runTier<ReferenceBook, ReferenceBook>(
            defaultTier(), kDefaultFirstSeed, kFirstFivePercent, makeClean, makeWithBugs(bug.bugs));
        INFO("bug: " << bug.name << " escaped " << kFirstFivePercent
                     << " streams without a mismatch");
        CHECK_FALSE(out.ok);
        if (!out.ok) {
            // WARN prints on success too, so the stream index of each catch is on record.
            WARN(bug.name << " caught at stream " << out.failing_stream << ": " << out.message);
        }
    }
}

TEST_CASE("harness: the property checks alone catch defects, with identical books on both sides",
          "[reference_book]") {
    // Both books carry the same defect, so the comparison can never differ: only the
    // property checks on book A (rules read from the header, judged against the stream's
    // own log) can fail. Expected, from reading what each check looks at, before running:
    // every defect except stp_past_exhaustion, which cancels own orders that really are
    // crossable and so looks legitimate from the outside; only the walk's stopping rule
    // (which the comparison covers) tells it apart.
    constexpr std::size_t kFirstFivePercent = 52;
    for (const NamedBug& bug : allBugs()) {
        const TierOutcome out = runTier<ReferenceBook, ReferenceBook>(
            defaultTier(), kDefaultFirstSeed, kFirstFivePercent, makeWithBugs(bug.bugs),
            makeWithBugs(bug.bugs));
        INFO("bug: " << bug.name);
        if (std::string(bug.name) == "stp_past_exhaustion") {
            CHECK(out.ok);
        } else {
            CHECK_FALSE(out.ok);
            WARN(bug.name << " caught by a property check at stream " << out.failing_stream
                          << ": " << out.message);
        }
    }
}

TEST_CASE("harness: a clean reference reports no defect under the mutation seeds",
          "[reference_book]") {
    // Guards the mutation test: the same streams with no bug must pass, so a caught
    // defect is the defect and not the harness.
    const TierOutcome out = runTier<ReferenceBook, ReferenceBook>(
        defaultTier(), kDefaultFirstSeed, 52, makeClean, makeClean);
    INFO(out.message);
    CHECK(out.ok);
}
