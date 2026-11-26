#include "equilibrium/agents/informed_trader.hpp"

#include <catch2/catch_test_macros.hpp>

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <vector>

#include "equilibrium/agent.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/fundamental_oracle.hpp"
#include "equilibrium/market.hpp"
#include "equilibrium/order_book.hpp"
#include "equilibrium/rng.hpp"
#include "equilibrium/types.hpp"

// InformedTrader is deterministic, so every branch of its rule (config.hpp,
// InformedTraderConfig) is tested at the request level with hand-computed numbers. At step
// 0 of a MarketGenerator the fundamental is exactly the opening price (an integer), and a
// book with one bid and one ask has a reference price that is an integer or a half, so
// s - entry is an integer in the boundary cases. The property test checks the threshold
// guarantee on random inputs; its seed is a small arbitrary number, never an evaluation
// seed (ADR-006).

using equilibrium::AgentAction;
using equilibrium::AgentId;
using equilibrium::BookView;
using equilibrium::Fill;
using equilibrium::FundamentalOracle;
using equilibrium::InformedTrader;
using equilibrium::InformedTraderConfig;
using equilibrium::MarketConfig;
using equilibrium::MarketGenerator;
using equilibrium::NewOrder;
using equilibrium::OrderBook;
using equilibrium::OrderId;
using equilibrium::OrderRequest;
using equilibrium::OrderType;
using equilibrium::Price;
using equilibrium::Qty;
using equilibrium::Rng;
using equilibrium::Side;
using equilibrium::SubmitStatus;
using equilibrium::opposite;

namespace {

constexpr Price kOpening = 10'000;
const AgentId kMe{1};
const AgentId kRival{2};

MarketConfig marketConfig(Price opening, double sigma) {
    MarketConfig c;
    c.opening_price_ticks = opening;
    c.drift_per_step = 0.0;
    c.sigma_quiet = sigma;
    c.sigma_stressed = sigma;
    c.p_quiet_to_stressed = 0.0;
    c.p_stressed_to_quiet = 0.0;
    return c;
}

InformedTraderConfig config(double entry, double exit, std::int64_t cap, std::int64_t qty,
                            std::int64_t lag) {
    InformedTraderConfig c;
    c.entry_threshold_ticks = entry;
    c.exit_threshold_ticks = exit;
    c.inventory_cap = cap;
    c.order_qty = qty;
    c.lag_steps = lag;
    return c;
}

// A book whose reference price is (bid + ask) / 2, made of two rival orders.
struct Book {
    Book(Price bid, Price ask) : book(kOpening) {
        rest(Side::Buy, bid);
        rest(Side::Sell, ask);
    }
    void rest(Side side, Price price) {
        const auto result = book.submit(
            NewOrder{OrderId{next_id++}, kRival, side, OrderType::Limit, price, 1});
        REQUIRE(result.status == SubmitStatus::Accepted);
        REQUIRE(result.trades.empty());
    }
    OrderBook book;
    std::uint64_t next_id = 1;
};

// A book with reference price `r` (an integer or a half).
Book bookWithReference(double r) {
    const double twice = std::round(2.0 * r);
    REQUIRE(twice / 2.0 == r);
    const auto lo = static_cast<Price>(std::floor(r));
    const auto hi = static_cast<Price>(std::ceil(r));
    return lo == hi ? Book(lo - 1, hi + 1) : Book(lo, hi);
}

AgentAction actOn(InformedTrader& trader, const OrderBook& book, std::int64_t step = 1) {
    const BookView view(book, kMe, step, {}, {});
    return trader.act(view);
}

void giveInventory(InformedTrader& trader, Qty q) {
    if (q == 0) {
        return;
    }
    trader.onFill(Fill{1, 1, OrderId{1000}, q > 0 ? Side::Buy : Side::Sell, kOpening,
                       q > 0 ? q : -q, 0, false});
    REQUIRE(trader.inventory() == q);
}

OrderRequest ioc(Side side, Price price, Qty qty) {
    return OrderRequest{side, OrderType::Ioc, price, qty};
}

// The market at step 0 (s = kOpening exactly) and a trader seeing it with `lag`.
struct Fixture {
    explicit Fixture(const InformedTraderConfig& c, Price opening = kOpening)
        : market(marketConfig(opening, 0.001), Rng(5), c.lag_steps),
          trader(c, FundamentalOracle(market, c.lag_steps)) {}
    MarketGenerator market;
    InformedTrader trader;
};

}  // namespace

TEST_CASE("InformedTrader: inventory follows fills, Buy adds and Sell subtracts",
          "[informed_trader]") {
    Fixture f(config(3.0, 1.0, 100, 20, 0));
    CHECK(f.trader.inventory() == 0);
    f.trader.onFill(Fill{1, 1, OrderId{1}, Side::Buy, 10'000, 7, 0, false});
    CHECK(f.trader.inventory() == 7);
    f.trader.onFill(Fill{2, 1, OrderId{2}, Side::Sell, 10'000, 12, 0, false});
    CHECK(f.trader.inventory() == -5);
}

TEST_CASE("InformedTrader: entry buy, s - entry an integer: priced exactly at it",
          "[informed_trader]") {
    // s = 10000, entry 3: the limit is floor(9997) = 9997 = s - entry (non-strict bound).
    Fixture f(config(3.0, 1.0, 100, 20, 0));
    const Book book = bookWithReference(9996.5);  // s - r = 3.5 > 3
    const AgentAction action = actOn(f.trader, book.book);
    REQUIRE(action.orders.size() == 1);
    CHECK(action.orders[0] == ioc(Side::Buy, 9'997, 20));
    CHECK(action.cancels.empty());
}

TEST_CASE("InformedTrader: entry needs s - r strictly above the threshold", "[informed_trader]") {
    Fixture f(config(3.0, 1.0, 100, 20, 0));
    const Book at_threshold = bookWithReference(9997.0);  // s - r = 3 exactly
    CHECK(actOn(f.trader, at_threshold.book).orders.empty());
    const Book sell_threshold = bookWithReference(10'003.0);  // r - s = 3 exactly
    CHECK(actOn(f.trader, sell_threshold.book).orders.empty());
}

TEST_CASE("InformedTrader: entry sell, s + entry an integer: priced exactly at it",
          "[informed_trader]") {
    Fixture f(config(3.0, 1.0, 100, 20, 0));
    const Book book = bookWithReference(10'003.5);  // r - s = 3.5 > 3
    const AgentAction action = actOn(f.trader, book.book);
    REQUIRE(action.orders.size() == 1);
    CHECK(action.orders[0] == ioc(Side::Sell, 10'003, 20));
}

TEST_CASE("InformedTrader: entry with a fractional threshold rounds away from the touch",
          "[informed_trader]") {
    Fixture f(config(2.5, 1.0, 100, 20, 0));
    // Buy: floor(10000 - 2.5) = 9997 < s - entry = 9997.5.
    const Book low = bookWithReference(9997.0);  // s - r = 3 > 2.5
    const AgentAction buy = actOn(f.trader, low.book);
    REQUIRE(buy.orders.size() == 1);
    CHECK(buy.orders[0] == ioc(Side::Buy, 9'997, 20));
    // Sell: ceil(10000 + 2.5) = 10003 > s + entry = 10002.5.
    const Book high = bookWithReference(10'003.0);
    const AgentAction sell = actOn(f.trader, high.book);
    REQUIRE(sell.orders.size() == 1);
    CHECK(sell.orders[0] == ioc(Side::Sell, 10'003, 20));
}

TEST_CASE("InformedTrader: nothing to do between the exit and entry thresholds",
          "[informed_trader]") {
    Fixture f(config(3.0, 1.0, 100, 20, 0));
    giveInventory(f.trader, 50);
    for (const double r : {9'997.0, 9'997.5, 9'998.0, 9'999.0, 10'001.0, 10'002.0, 10'003.0}) {
        INFO("r " << r);  // 1 <= |s - r| <= 3
        const Book book = bookWithReference(r);
        CHECK(actOn(f.trader, book.book).orders.empty());
    }
}

TEST_CASE("InformedTrader: unwinds a long position with a sell priced at ceil(s - exit)",
          "[informed_trader]") {
    Fixture f(config(3.0, 1.0, 100, 20, 0));
    giveInventory(f.trader, 50);
    // |s - r| = 0.5 < 1: unwind. Sell at ceil(10000 - 1) = 9999, size min(20, 50).
    const Book book = bookWithReference(10'000.5);
    const AgentAction action = actOn(f.trader, book.book);
    REQUIRE(action.orders.size() == 1);
    CHECK(action.orders[0] == ioc(Side::Sell, 9'999, 20));

    // The exit bound is strict: |s - r| = exit does nothing.
    const Book edge = bookWithReference(9'999.0);
    CHECK(actOn(f.trader, edge.book).orders.empty());
    const Book edge2 = bookWithReference(10'001.0);
    CHECK(actOn(f.trader, edge2.book).orders.empty());
}

TEST_CASE("InformedTrader: unwinds a short position with a buy priced at floor(s + exit)",
          "[informed_trader]") {
    Fixture f(config(3.0, 1.0, 100, 20, 0));
    giveInventory(f.trader, -50);
    const Book book = bookWithReference(9'999.5);  // |s - r| = 0.5 < 1
    const AgentAction action = actOn(f.trader, book.book);
    REQUIRE(action.orders.size() == 1);
    CHECK(action.orders[0] == ioc(Side::Buy, 10'001, 20));
}

TEST_CASE("InformedTrader: an unwind never goes past zero", "[informed_trader]") {
    Fixture f(config(3.0, 1.0, 100, 20, 0));
    const Book book = bookWithReference(10'000.0);

    giveInventory(f.trader, 7);
    AgentAction action = actOn(f.trader, book.book);
    REQUIRE(action.orders.size() == 1);
    CHECK(action.orders[0] == ioc(Side::Sell, 9'999, 7));  // |q| = 7 < order_qty
    f.trader.onFill(Fill{2, 1, OrderId{2}, Side::Sell, 9'999, 7, 0, false});
    CHECK(f.trader.inventory() == 0);
    CHECK(actOn(f.trader, book.book).orders.empty());  // flat: nothing to unwind

    Fixture g(config(3.0, 1.0, 100, 20, 0));
    giveInventory(g.trader, -3);
    action = actOn(g.trader, book.book);
    REQUIRE(action.orders.size() == 1);
    CHECK(action.orders[0] == ioc(Side::Buy, 10'001, 3));
}

TEST_CASE("InformedTrader: exit_threshold_ticks = 0 never unwinds by threshold",
          "[informed_trader]") {
    Fixture f(config(3.0, 0.0, 100, 20, 0));
    giveInventory(f.trader, 50);
    const Book book = bookWithReference(10'000.0);  // s = r
    CHECK(actOn(f.trader, book.book).orders.empty());
}

TEST_CASE("InformedTrader: an entry that reduces inventory is priced like any entry",
          "[informed_trader]") {
    // Long 50 and the signal says sell: a sell entry at ceil(s + entry), not an unwind.
    Fixture f(config(3.0, 1.0, 100, 20, 0));
    giveInventory(f.trader, 50);
    const Book high = bookWithReference(10'004.0);  // r - s = 4 > 3
    AgentAction action = actOn(f.trader, high.book);
    REQUIRE(action.orders.size() == 1);
    CHECK(action.orders[0] == ioc(Side::Sell, 10'003, 20));

    // Short 50 and the signal says buy.
    Fixture g(config(3.0, 1.0, 100, 20, 0));
    giveInventory(g.trader, -50);
    const Book low = bookWithReference(9'996.0);
    action = actOn(g.trader, low.book);
    REQUIRE(action.orders.size() == 1);
    CHECK(action.orders[0] == ioc(Side::Buy, 9'997, 20));
}

TEST_CASE("InformedTrader: sizes are clipped by the room under the cap, both directions",
          "[informed_trader]") {
    const Book low = bookWithReference(9'990.0);   // buy signal
    const Book high = bookWithReference(10'010.0); // sell signal

    struct Case {
        Qty inventory;
        Side side;
        Qty expected_qty;  // 0: no order
    };
    // cap 100, order_qty 20: a buy has room 100 - q, a sell has room 100 + q.
    const std::vector<Case> cases = {
        {0, Side::Buy, 20},    {85, Side::Buy, 15},   {99, Side::Buy, 1},
        {100, Side::Buy, 0},   {-100, Side::Buy, 20}, {-90, Side::Buy, 20},
        {0, Side::Sell, 20},   {-85, Side::Sell, 15}, {-99, Side::Sell, 1},
        {-100, Side::Sell, 0}, {100, Side::Sell, 20}, {90, Side::Sell, 20},
    };
    for (const Case& c : cases) {
        INFO("inventory " << c.inventory << (c.side == Side::Buy ? " buy" : " sell"));
        Fixture f(config(3.0, 1.0, 100, 20, 0));
        giveInventory(f.trader, c.inventory);
        const AgentAction action =
            actOn(f.trader, (c.side == Side::Buy ? low : high).book);
        if (c.expected_qty == 0) {
            CHECK(action.orders.empty());
        } else {
            REQUIRE(action.orders.size() == 1);
            CHECK(action.orders[0].side == c.side);
            CHECK(action.orders[0].type == OrderType::Ioc);
            CHECK(action.orders[0].qty == c.expected_qty);
        }
    }
}

TEST_CASE("InformedTrader: an unwind price outside the valid range is not sent",
          "[informed_trader]") {
    // s = 100 (the opening price), exit 500: a long unwind sells at ceil(100 - 500) < 1.
    Fixture f(config(1'000.0, 500.0, 100, 20, 0), 100);
    giveInventory(f.trader, 10);
    OrderBook book(100);  // empty: r = 100, |s - r| = 0 < exit
    const AgentAction action = actOn(f.trader, book);
    CHECK(action.orders.empty());

    // The short side of the same case is fine: floor(100 + 500) = 600.
    Fixture g(config(1'000.0, 500.0, 100, 20, 0), 100);
    giveInventory(g.trader, -10);
    const AgentAction buy = actOn(g.trader, book);
    REQUIRE(buy.orders.size() == 1);
    CHECK(buy.orders[0] == ioc(Side::Buy, 600, 10));
}

TEST_CASE("InformedTrader: property, no fill is ever inside the thresholds and the cap holds",
          "[informed_trader]") {
    // Random fundamentals (the market's own path), references and inventories. The
    // properties are stated on the request: every price a fill can have lies on the right
    // side of s - entry / s + entry for an entry, s - exit / s + exit for an unwind.
    Rng rng(2024);
    constexpr std::int64_t kCap = 60;
    constexpr std::int64_t kQty = 25;
    int entries = 0;
    int unwinds = 0;
    int idle = 0;
    for (const double entry : {0.5, 2.5, 3.0, 7.0}) {
        for (const double exit : {0.0, 0.25, 1.0}) {
            MarketGenerator market(marketConfig(kOpening, 0.002), Rng(11), 0);
            const InformedTraderConfig c = config(entry, exit, kCap, kQty, 0);
            const FundamentalOracle oracle(market, 0);
            for (int i = 0; i < 400; ++i) {
                market.step();
                const double s = oracle.value();
                const double r = std::floor(s) + 0.5 * static_cast<double>(rng.uniformInt(21)) -
                                 5.0;  // within +-5 of s, a half-integer grid
                InformedTrader trader(c, oracle);
                const Qty q = static_cast<Qty>(rng.uniformInt(2 * kCap + 1)) - kCap;
                giveInventory(trader, q);
                const Book book = bookWithReference(r);
                const AgentAction action = actOn(trader, book.book);
                const double d = s - r;

                REQUIRE(action.orders.size() <= 1);
                REQUIRE(action.cancels.empty());
                if (action.orders.empty()) {
                    ++idle;
                    continue;
                }
                const OrderRequest& o = action.orders[0];
                REQUIRE(o.type == OrderType::Ioc);
                REQUIRE(o.qty >= 1);
                REQUIRE(o.qty <= kQty);
                const Qty after = q + (o.side == Side::Buy ? o.qty : -o.qty);
                REQUIRE(after >= -kCap);
                REQUIRE(after <= kCap);
                const auto p = static_cast<double>(o.price);
                if (d > entry || -d > entry) {
                    ++entries;
                    REQUIRE(o.side == (d > 0 ? Side::Buy : Side::Sell));
                    if (o.side == Side::Buy) {
                        REQUIRE(p <= s - entry);
                        REQUIRE(p > s - entry - 1.0);
                    } else {
                        REQUIRE(p >= s + entry);
                        REQUIRE(p < s + entry + 1.0);
                    }
                } else {
                    ++unwinds;
                    REQUIRE(std::fabs(d) < exit);
                    REQUIRE(q != 0);
                    REQUIRE(o.side == (q > 0 ? Side::Sell : Side::Buy));
                    REQUIRE(o.qty <= (q > 0 ? q : -q));  // never past zero
                    if (o.side == Side::Sell) {
                        REQUIRE(p >= s - exit);
                    } else {
                        REQUIRE(p <= s + exit);
                    }
                }
            }
        }
    }
    // Not vacuous: all three kinds of outcome occurred.
    CHECK(entries > 100);
    CHECK(unwinds > 20);
    CHECK(idle > 100);
}

TEST_CASE("InformedTrader: the lagged variant sees V at exactly max(0, t - lag)",
          "[informed_trader]") {
    // The trader's request is a function of s alone (r fixed, entry tiny, cap large), so
    // comparing it with the request predicted from the recorded path shows which step's
    // V it read. The recorded path is the market's own fundamental() after each step().
    constexpr std::int64_t kMaxLag = 20;
    constexpr double kEntry = 0.01;
    for (const std::int64_t lag : {std::int64_t{0}, std::int64_t{1}, std::int64_t{5},
                                   std::int64_t{20}}) {
        INFO("lag " << lag);
        MarketGenerator market(marketConfig(kOpening, 0.01), Rng(77), kMaxLag);
        const FundamentalOracle oracle(market, lag);
        REQUIRE(oracle.lagSteps() == lag);
        InformedTrader trader(config(kEntry, 0.0, 1'000'000, 10, lag), oracle);
        const OrderBook book(kOpening);  // empty: r = 10000 exactly

        std::vector<double> path = {market.fundamental()};  // path[t] = V_t
        REQUIRE(path[0] == static_cast<double>(kOpening));
        int differs_from_current = 0;
        int predicted_orders = 0;
        for (std::int64_t t = 0; t <= 60; ++t) {
            if (t > 0) {
                market.step();
                path.push_back(market.fundamental());
            }
            const std::int64_t seen_step = std::max<std::int64_t>(0, t - lag);
            const double s = path[static_cast<std::size_t>(seen_step)];
            REQUIRE(oracle.value() == s);
            if (s != path.back()) {
                ++differs_from_current;
            }

            // Predicted request, from the rule (config.hpp), with r = 10000.
            const double r = static_cast<double>(kOpening);
            std::vector<OrderRequest> expected;
            if (s - r > kEntry) {
                expected.push_back(
                    ioc(Side::Buy, static_cast<Price>(std::floor(s - kEntry)), 10));
            } else if (r - s > kEntry) {
                expected.push_back(
                    ioc(Side::Sell, static_cast<Price>(std::ceil(s + kEntry)), 10));
            }
            predicted_orders += static_cast<int>(expected.size());
            const AgentAction action = actOn(trader, book, t + 1);
            REQUIRE(action.orders == expected);
            // Keep the inventory at zero, so every step is judged on s alone.
            for (const OrderRequest& o : action.orders) {
                trader.onFill(Fill{1, t, OrderId{1}, opposite(o.side), kOpening, o.qty, 0, false});
                trader.onFill(Fill{2, t, OrderId{2}, o.side, kOpening, o.qty, 0, false});
            }
            REQUIRE(trader.inventory() == 0);
        }
        CHECK(predicted_orders > 20);
        if (lag == 0) {
            CHECK(differs_from_current == 0);
        } else {
            CHECK(differs_from_current > 20);  // a different lag really reads a different V
        }
    }
}

// ---- Participation limit (ADR-008) -------------------------------------------------

namespace {

InformedTraderConfig limited(double p, std::int64_t qty = 20, std::int64_t cap = 100) {
    InformedTraderConfig c = config(3.0, 1.0, cap, qty, 0);
    c.max_participation = p;
    return c;
}

struct Rest {
    Side side;
    Price price;
    Qty qty;
};

// A book made of the given resting orders (two orders at one price share a level).
struct DepthBook {
    explicit DepthBook(const std::vector<Rest>& orders) : book(kOpening) {
        for (const Rest& o : orders) {
            const auto result = book.submit(NewOrder{OrderId{next_id++}, kRival, o.side,
                                                     OrderType::Limit, o.price, o.qty});
            REQUIRE(result.status == SubmitStatus::Accepted);
            REQUIRE(result.trades.empty());
        }
    }
    OrderBook book;
    std::uint64_t next_id = 1;
};

}  // namespace

TEST_CASE("InformedTrader: p = 1 reads no depth, an empty opposite side still gets the IOC",
          "[informed_trader][participation]") {
    // No orders and opening price 9990: r = 9990, s - r = 10 > 3, buy at 9997.
    Fixture f(limited(1.0));
    const OrderBook empty(9'990);
    const AgentAction action = actOn(f.trader, empty);
    REQUIRE(action.orders.size() == 1);
    CHECK(action.orders[0] == ioc(Side::Buy, 9'997, 20));

    // Room under the cap still applies: inventory 95, cap 100 -> 5.
    Fixture g(limited(1.0));
    giveInventory(g.trader, 95);
    const AgentAction capped = actOn(g.trader, empty);
    REQUIRE(capped.orders.size() == 1);
    CHECK(capped.orders[0] == ioc(Side::Buy, 9'997, 5));

    // The default is 1.0.
    CHECK(InformedTraderConfig{}.max_participation == 1.0);
}

TEST_CASE("InformedTrader: p = 1 with less depth than the order still sends the full size",
          "[informed_trader][participation]") {
    Fixture f(limited(1.0));
    const DepthBook book({{Side::Buy, 9'996, 1}, {Side::Sell, 9'997, 3}});  // r = 9996.5, D = 3
    const AgentAction action = actOn(f.trader, book.book);
    REQUIRE(action.orders.size() == 1);
    CHECK(action.orders[0] == ioc(Side::Buy, 9'997, 20));
}

TEST_CASE("InformedTrader: p = 0.5 entry buy sizes floor(p * D) over acceptable asks only",
          "[informed_trader][participation]") {
    // Limit 9997. Acceptable asks: 9997 (6 + 4); 9998 and 9999 are beyond the limit.
    const DepthBook book({{Side::Buy, 9'996, 1},
                          {Side::Sell, 9'997, 6},
                          {Side::Sell, 9'997, 4},
                          {Side::Sell, 9'998, 100},
                          {Side::Sell, 9'999, 50}});
    Fixture f(limited(0.5));
    const AgentAction action = actOn(f.trader, book.book);
    REQUIRE(action.orders.size() == 1);
    CHECK(action.orders[0] == ioc(Side::Buy, 9'997, 5));  // floor(0.5 * 10), not of 160

    // order_qty smaller than floor(p * D) wins.
    Fixture g(limited(0.5, 4));
    const AgentAction small = actOn(g.trader, book.book);
    REQUIRE(small.orders.size() == 1);
    CHECK(small.orders[0] == ioc(Side::Buy, 9'997, 4));

    // p = 0.25: floor(2.5) = 2.
    Fixture h(limited(0.25));
    const AgentAction quarter = actOn(h.trader, book.book);
    REQUIRE(quarter.orders.size() == 1);
    CHECK(quarter.orders[0] == ioc(Side::Buy, 9'997, 2));

    // Acceptable depth spread over two levels is summed (limit 9997, bid 9995).
    const DepthBook two_levels({{Side::Buy, 9'995, 1},
                                {Side::Sell, 9'996, 3},
                                {Side::Sell, 9'997, 9},
                                {Side::Sell, 9'998, 40}});  // r = 9995.5
    Fixture k(limited(0.5));
    const AgentAction two = actOn(k.trader, two_levels.book);
    REQUIRE(two.orders.size() == 1);
    CHECK(two.orders[0] == ioc(Side::Buy, 9'997, 6));  // D = 12
}

TEST_CASE("InformedTrader: p = 0.5 entry sell sizes floor(p * D) over acceptable bids only",
          "[informed_trader][participation]") {
    // Limit ceil(10003) = 10003. Acceptable bids: 10003 (7 + 5); 10002 is below the limit.
    const DepthBook book({{Side::Buy, 10'003, 7},
                          {Side::Buy, 10'003, 5},
                          {Side::Buy, 10'002, 80},
                          {Side::Sell, 10'004, 1}});  // r = 10003.5
    Fixture f(limited(0.5));
    const AgentAction action = actOn(f.trader, book.book);
    REQUIRE(action.orders.size() == 1);
    CHECK(action.orders[0] == ioc(Side::Sell, 10'003, 6));  // floor(0.5 * 12)
}

TEST_CASE("InformedTrader: p = 0.5 unwinds are limited too, long and short",
          "[informed_trader][participation]") {
    // Long 50, |s - r| = 0.5 < 1: sell limit ceil(s - 1) = 9999. Acceptable bids >= 9999.
    const DepthBook bids({{Side::Buy, 10'000, 9},
                          {Side::Buy, 9'999, 5},
                          {Side::Buy, 9'998, 100},
                          {Side::Sell, 10'001, 1}});  // r = 10000.5
    Fixture f(limited(0.5));
    giveInventory(f.trader, 50);
    const AgentAction sell = actOn(f.trader, bids.book);
    REQUIRE(sell.orders.size() == 1);
    CHECK(sell.orders[0] == ioc(Side::Sell, 9'999, 7));  // D = 14

    // |inventory| below floor(p * D): the position caps the size first.
    Fixture f2(limited(0.5));
    giveInventory(f2.trader, 3);
    const AgentAction capped = actOn(f2.trader, bids.book);
    REQUIRE(capped.orders.size() == 1);
    CHECK(capped.orders[0] == ioc(Side::Sell, 9'999, 3));

    // Short 50: buy limit floor(s + 1) = 10001. Acceptable asks <= 10001.
    const DepthBook asks({{Side::Buy, 9'999, 1},
                          {Side::Sell, 10'000, 3},
                          {Side::Sell, 10'001, 4},
                          {Side::Sell, 10'002, 100}});  // r = 9999.5
    Fixture g(limited(0.5));
    giveInventory(g.trader, -50);
    const AgentAction buy = actOn(g.trader, asks.book);
    REQUIRE(buy.orders.size() == 1);
    CHECK(buy.orders[0] == ioc(Side::Buy, 10'001, 3));  // floor(0.5 * 7)
}

TEST_CASE("InformedTrader: a size that floors to zero sends nothing",
          "[informed_trader][participation]") {
    const DepthBook thin({{Side::Buy, 9'996, 1}, {Side::Sell, 9'997, 1}, {Side::Sell, 9'998, 99}});
    Fixture f(limited(0.5));  // D = 1, floor(0.5) = 0
    CHECK(actOn(f.trader, thin.book).orders.empty());

    // No acceptable depth at all (the only ask is beyond the limit).
    const DepthBook far({{Side::Buy, 9'996, 1}, {Side::Sell, 9'999, 50}});
    Fixture g(limited(0.5));
    CHECK(actOn(g.trader, far.book).orders.empty());

    // An empty opposite side.
    const OrderBook empty(9'990);
    Fixture h(limited(0.5));
    CHECK(actOn(h.trader, empty).orders.empty());
}

TEST_CASE("InformedTrader: with p < 1 the order never takes the whole acceptable depth",
          "[informed_trader][participation]") {
    for (const double p : {0.9, 0.5, 0.25, 0.125}) {
        for (Qty d = 1; d <= 40; ++d) {
            const DepthBook book({{Side::Buy, 9'996, 1}, {Side::Sell, 9'997, d}});
            Fixture f(limited(p, 1'000, 1'000'000));
            const AgentAction action = actOn(f.trader, book.book);
            if (action.orders.empty()) {
                continue;
            }
            REQUIRE(action.orders[0].qty ==
                    static_cast<Qty>(std::floor(p * static_cast<double>(d))));
            REQUIRE(action.orders[0].qty < d);
        }
    }
}
