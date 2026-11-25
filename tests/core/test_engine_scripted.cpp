#include "equilibrium/engine.hpp"

#include <catch2/catch_test_macros.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <map>
#include <memory>
#include <vector>

#include "engine_test_agents.hpp"
#include "equilibrium/agent.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/order_book.hpp"
#include "equilibrium/types.hpp"

// Engine behaviour driven by scripted agents: step order, request validation, the
// maker_marketable counter, and what agents are told (fills, tape, own orders).

namespace et = equilibrium::engine_test;
using equilibrium::AgentAction;
using equilibrium::AgentId;
using equilibrium::BookView;
using equilibrium::Config;
using equilibrium::EngineStatus;
using equilibrium::Fill;
using equilibrium::kMaxOrderQty;
using equilibrium::kMaxPriceTicks;
using equilibrium::kMinPriceTicks;
using equilibrium::OrderId;
using equilibrium::OrderRequest;
using equilibrium::OrderType;
using equilibrium::Price;
using equilibrium::PublicTrade;
using equilibrium::Qty;
using equilibrium::RestingOrder;
using equilibrium::SeatRole;
using equilibrium::Side;
using equilibrium::SimulationEngine;

namespace {

// Cancel everything the agent has resting and quote both sides around `centre`.
AgentAction requote(const BookView& view, Price bid, Price ask, Qty qty) {
    AgentAction action;
    for (const RestingOrder& own : view.ownOrders()) {
        action.cancels.push_back(own.id);
    }
    action.orders.push_back(OrderRequest{Side::Buy, OrderType::Limit, bid, qty});
    action.orders.push_back(OrderRequest{Side::Sell, OrderType::Limit, ask, qty});
    return action;
}

}  // namespace

// Case 5. Every noise order is a market order, so the only liquidity is the scripted
// maker's quotes: a noise order can trade only if those quotes were already in the
// book when arrivals began (maker phase before arrival phase). A maker's own view
// holds no trade of the current step (it acts before arrivals), and the trader seat,
// whose slot is shuffled among the noise slots, acts exactly once per step with a
// varying number of trades already done in front of it.
TEST_CASE("engine: step order, maker phase before arrivals", "[engine]") {
    constexpr std::int64_t kSteps = 600;
    Config config = et::makeConfig(61, kSteps);
    config.noise.p_market = 1.0;

    et::SeatSet seats;
    auto* maker = seats.add(
        SeatRole::Maker, std::make_unique<et::ScriptedAgent>([](const BookView& view, std::int64_t) {
            return requote(view, 9'900, 10'100, 100'000);
        }));
    auto* trader = seats.add(SeatRole::Trader, std::make_unique<et::ScriptedAgent>());

    et::RecordingSink sink;
    SimulationEngine engine(config, seats.factory(), &sink);

    std::vector<std::int64_t> noise_this_step;
    for (std::int64_t t = 1; t <= kSteps; ++t) {
        const std::int64_t before = engine.stats().noise_orders;
        REQUIRE(engine.step() == EngineStatus::Running);
        noise_this_step.push_back(engine.stats().noise_orders - before);
    }

    REQUIRE(maker->calls == kSteps);
    REQUIRE(trader->calls == kSteps);
    REQUIRE(maker->views.size() == static_cast<std::size_t>(kSteps));
    REQUIRE(trader->views.size() == static_cast<std::size_t>(kSteps));

    // Each noise market order meets the maker's quote: exactly one trade each.
    const auto& stats = engine.stats();
    CHECK(stats.noise_orders > 1000);
    CHECK(stats.trades == stats.noise_orders);
    CHECK(stats.orders_submitted == stats.noise_orders + 2 * kSteps);
    CHECK(stats.rejected_orders == 0);
    CHECK(stats.rejected_cancels == 0);
    CHECK(stats.maker_marketable == 0);
    for (const auto& step : sink.steps) {
        for (const auto& record : step.trade_records) {
            CHECK(record.resting_agent == AgentId{1});
            CHECK(record.incoming_agent == AgentId{0});
            CHECK((record.price == 9'900 || record.price == 10'100));
        }
    }

    bool trader_first = false;
    bool trader_last = false;
    bool trader_middle = false;
    for (std::int64_t t = 1; t <= kSteps; ++t) {
        const auto index = static_cast<std::size_t>(t - 1);
        const et::SeenView& maker_view = maker->views[index];
        const et::SeenView& trader_view = trader->views[index];
        REQUIRE(maker_view.step == t);
        REQUIRE(maker_view.self == AgentId{1});
        REQUIRE(trader_view.step == t);
        REQUIRE(trader_view.self == AgentId{2});

        // The maker acts before any arrival: no trade of step t is on its tape, and the
        // tape holds exactly the previous step's trades.
        const auto in_step = [&](const et::SeenView& view, std::int64_t step) {
            return std::count_if(view.tape.begin(), view.tape.end(),
                                 [&](const PublicTrade& trade) { return trade.step == step; });
        };
        REQUIRE(in_step(maker_view, t) == 0);
        const std::int64_t previous_trades = t == 1 ? 0 : sink.steps[index - 1].trades;
        REQUIRE(in_step(maker_view, t - 1) == previous_trades);
        if (t >= 2) {
            REQUIRE(maker_view.own.size() == 2);  // last step's quotes, still resting
            REQUIRE(maker_view.own[0].id < maker_view.own[1].id);
        }

        // The trader's slot is among the noise slots: it has seen between 0 and k of
        // this step's k trades.
        const std::int64_t k = noise_this_step[index];
        const std::int64_t seen = in_step(trader_view, t);
        REQUIRE(seen <= k);
        trader_first = trader_first || (k > 0 && seen == 0);
        trader_last = trader_last || (k > 0 && seen == k);
        trader_middle = trader_middle || (seen > 0 && seen < k);
    }
    // 600 steps of a uniform slot among about 3 noise slots plus its own: every
    // position class occurs (a trader stuck first or last would show up here).
    CHECK(trader_first);
    CHECK(trader_last);
    CHECK(trader_middle);
}

// Case 6.
TEST_CASE("engine: requests are validated and ownership is enforced", "[engine]") {
    Config config = et::makeConfig(62, 10);
    config.noise.arrival_rate = 0.0;  // no noise: order ids are exactly the scripted ones

    et::SeatSet seats;
    auto* maker = seats.add(
        SeatRole::Maker,
        std::make_unique<et::ScriptedAgent>([](const BookView&, std::int64_t call) {
            return call == 0 ? et::oneOrder(Side::Sell, OrderType::Limit, 10'100, 10)
                             : AgentAction{};
        }));
    auto* trader = seats.add(
        SeatRole::Trader,
        std::make_unique<et::ScriptedAgent>([](const BookView&, std::int64_t call) {
            AgentAction action;
            if (call == 0) {
                // Seat 1's order is OrderId 1: not ours. 999 never existed.
                action.cancels = {OrderId{1}, OrderId{999}};
            } else if (call == 1) {
                action.orders = {
                    OrderRequest{Side::Buy, OrderType::Limit, 9'000, 0},                 // qty 0
                    OrderRequest{Side::Buy, OrderType::Limit, 9'000, kMaxOrderQty + 1},  // too big
                    OrderRequest{Side::Buy, OrderType::Limit, 0, 5},                     // price 0
                    OrderRequest{Side::Buy, OrderType::Ioc, kMaxPriceTicks + 1, 5},      // too high
                    OrderRequest{Side::Buy, OrderType::Limit, -7, 5},                    // negative
                    OrderRequest{Side::Buy, OrderType::Limit, 9'000, -1},                // qty < 0
                    OrderRequest{Side::Buy, OrderType::Market, 0, 1},   // Market ignores price
                    OrderRequest{Side::Buy, OrderType::Limit, 9'000, 5},
                };
            } else if (call == 2) {
                // The first cancel is ours and resting; the second finds nothing.
                action.cancels = {OrderId{3}, OrderId{3}};
            }
            return action;
        }));

    SimulationEngine engine(config, seats.factory());

    // Step 1: the maker's ask is order 1. The trader cancels it (not its own) and an
    // id that never existed: two rejected cancels, the order untouched.
    REQUIRE(engine.step() == EngineStatus::Running);
    CHECK(engine.stats().rejected_cancels == 2);
    CHECK(engine.stats().orders_submitted == 1);
    const auto ask = engine.book().find(OrderId{1});
    REQUIRE(ask.has_value());
    CHECK(ask->agent == AgentId{1});
    CHECK(ask->remaining == 10);

    // Step 2: six invalid orders are rejected without consuming an id, so the Market
    // order is OrderId 2 and the valid Limit buy is OrderId 3.
    REQUIRE(engine.step() == EngineStatus::Running);
    CHECK(engine.stats().rejected_orders == 6);
    CHECK(engine.stats().orders_submitted == 3);
    REQUIRE(trader->fills.size() == 1);
    CHECK(trader->fills[0].order == OrderId{2});
    CHECK(trader->fills[0].passive == false);
    CHECK(trader->fills[0].qty == 1);
    CHECK(trader->fills[0].price == 10'100);
    CHECK(trader->fills[0].order_remaining == 0);
    REQUIRE(maker->fills.size() == 1);
    CHECK(maker->fills[0].passive == true);
    CHECK(maker->fills[0].order == OrderId{1});
    CHECK(maker->fills[0].order_remaining == 9);
    CHECK(maker->fills[0].side == Side::Sell);
    CHECK(trader->fills[0].side == Side::Buy);
    CHECK(engine.ledger().inventory(AgentId{2}) == 1);
    CHECK(engine.ledger().inventory(AgentId{1}) == -1);
    CHECK(engine.ledger().cash(AgentId{2}) == -10'100);
    const auto bid = engine.book().find(OrderId{3});
    REQUIRE(bid.has_value());
    CHECK(bid->agent == AgentId{2});
    CHECK(bid->price == 9'000);
    CHECK(bid->remaining == 5);
    CHECK(engine.book().find(OrderId{2}) == std::nullopt);  // a market order never rests
    CHECK(engine.invariantViolation().empty());

    // Step 3: a cancel of the trader's own resting order works; repeating it is
    // rejected because the order is no longer resting.
    REQUIRE(engine.step() == EngineStatus::Running);
    CHECK(engine.book().find(OrderId{3}) == std::nullopt);
    CHECK(engine.stats().rejected_cancels == 3);
    CHECK(engine.stats().rejected_orders == 6);
    CHECK(engine.invariantViolation().empty());
}

// Case 7, part 1: a maker order that trades is booked and counted.
TEST_CASE("engine: a marketable maker order is booked and counted", "[engine]") {
    Config config = et::makeConfig(71, 10);
    config.noise.arrival_rate = 0.0;

    // Seat 1 is a trader that rests an ask in step 1 (the stand-in for a noise ask);
    // seat 2 is a maker that buys above it in step 2.
    et::SeatSet seats;
    auto* trader = seats.add(
        SeatRole::Trader,
        std::make_unique<et::ScriptedAgent>([](const BookView&, std::int64_t call) {
            return call == 0 ? et::oneOrder(Side::Sell, OrderType::Limit, 10'100, 10)
                             : AgentAction{};
        }));
    auto* maker = seats.add(
        SeatRole::Maker,
        std::make_unique<et::ScriptedAgent>([](const BookView&, std::int64_t call) {
            return call == 1 ? et::oneOrder(Side::Buy, OrderType::Limit, 10'200, 5)
                             : AgentAction{};
        }));
    SimulationEngine engine(config, seats.factory());

    REQUIRE(engine.step() == EngineStatus::Running);
    CHECK(engine.stats().maker_marketable == 0);
    REQUIRE(engine.book().find(OrderId{1}).has_value());

    REQUIRE(engine.step() == EngineStatus::Running);
    CHECK(engine.stats().maker_marketable == 1);
    CHECK(engine.stats().trades == 1);
    CHECK(engine.ledger().inventory(AgentId{2}) == 5);
    CHECK(engine.ledger().cash(AgentId{2}) == -5 * 10'100);  // at the resting price
    CHECK(engine.ledger().inventory(AgentId{1}) == -5);
    CHECK(engine.ledger().cash(AgentId{1}) == 5 * 10'100);
    REQUIRE(maker->fills.size() == 1);
    CHECK(maker->fills[0].passive == false);
    CHECK(maker->fills[0].order == OrderId{2});
    CHECK(maker->fills[0].side == Side::Buy);
    REQUIRE(trader->fills.size() == 1);
    CHECK(trader->fills[0].passive == true);
    CHECK(trader->fills[0].order_remaining == 5);
    CHECK(engine.book().find(OrderId{2}) == std::nullopt);  // filled whole
    REQUIRE(engine.book().find(OrderId{1}).has_value());
    CHECK(engine.book().find(OrderId{1})->remaining == 5);
    CHECK(engine.invariantViolation().empty());
}

// Case 7, part 2: a maker that crosses its own resting order triggers self-trade
// prevention, which is counted too.
TEST_CASE("engine: a self-crossing maker order is counted", "[engine]") {
    Config config = et::makeConfig(72, 10);
    config.noise.arrival_rate = 0.0;

    et::SeatSet seats;
    auto* maker = seats.add(
        SeatRole::Maker,
        std::make_unique<et::ScriptedAgent>([](const BookView&, std::int64_t call) {
            if (call == 0) {
                return et::oneOrder(Side::Sell, OrderType::Limit, 10'100, 10);
            }
            if (call == 1) {
                return et::oneOrder(Side::Buy, OrderType::Limit, 10'200, 5);
            }
            return AgentAction{};
        }));
    SimulationEngine engine(config, seats.factory());

    REQUIRE(engine.step() == EngineStatus::Running);
    CHECK(engine.stats().maker_marketable == 0);
    REQUIRE(engine.book().find(OrderId{1}).has_value());

    REQUIRE(engine.step() == EngineStatus::Running);
    CHECK(engine.stats().maker_marketable == 1);
    CHECK(engine.stats().trades == 0);  // self-trade prevention, no trade
    CHECK(engine.book().find(OrderId{1}) == std::nullopt);  // its own ask was cancelled
    const auto bid = engine.book().find(OrderId{2});
    REQUIRE(bid.has_value());  // the buy then rests
    CHECK(bid->remaining == 5);
    CHECK(engine.invariantViolation().empty());  // ownership table followed the book

    REQUIRE(engine.step() == EngineStatus::Running);
    REQUIRE(maker->views.size() == 3);
    REQUIRE(maker->views[2].own.size() == 1);
    CHECK(maker->views[2].own[0].id == OrderId{2});
    CHECK(engine.stats().maker_marketable == 1);
}

namespace {

// What the test scripts do each step, as a function of the call number.
AgentAction quoter(const BookView& view, Price spread, Qty qty) {
    const auto ref = view.referencePrice();
    const auto centre = static_cast<Price>(ref);
    return requote(view, centre - spread, centre + 1 + spread, qty);
}

AgentAction variedTrader(const BookView& view, std::int64_t call) {
    const auto centre = static_cast<Price>(view.referencePrice());
    switch (call % 4) {
        case 0:
            return et::oneOrder(Side::Sell, OrderType::Ioc, kMinPriceTicks, 7);
        case 1:
            return et::oneOrder(Side::Buy, OrderType::Limit, centre - 3, 4);
        case 2:
            return et::oneOrder(Side::Buy, OrderType::Market, 0, 12);
        default: {
            AgentAction action;
            for (const RestingOrder& own : view.ownOrders()) {
                action.cancels.push_back(own.id);
            }
            return action;
        }
    }
}

}  // namespace

// Case 8. Three scripted agents (two makers and a trader) in a noisy market. What
// each is told must agree with what the engine's sink saw.
TEST_CASE("engine: fills, tape and own orders as the agents see them", "[engine]") {
    constexpr std::int64_t kSteps = 1500;
    Config config = et::makeConfig(81, kSteps);

    std::vector<et::LoggedFill> fill_log;
    et::SeatSet seats;
    auto* maker_a = seats.add(SeatRole::Maker, std::make_unique<et::ScriptedAgent>(
                                                   [](const BookView& view, std::int64_t) {
                                                       return quoter(view, 2, 20);
                                                   }));
    auto* maker_b = seats.add(SeatRole::Maker, std::make_unique<et::ScriptedAgent>(
                                                   [](const BookView& view, std::int64_t) {
                                                       return quoter(view, 3, 7);
                                                   }));
    auto* trader = seats.add(SeatRole::Trader, std::make_unique<et::ScriptedAgent>(variedTrader));
    et::ScriptedAgent* agents[3] = {maker_a, maker_b, trader};

    et::RecordingSink sink;
    SimulationEngine engine(config, seats.factory(), &sink);

    // Inside act(): the view's own orders must be exactly the agent's orders in the
    // book, ascending; remember how many trades the engine had booked at that moment.
    std::vector<std::vector<std::uint64_t>> trades_before(3);
    std::int64_t own_mismatches = 0;
    for (int i = 0; i < 3; ++i) {
        agents[i]->tag = i + 1;
        agents[i]->fill_log = &fill_log;
        agents[i]->on_act = [&, i](const BookView& view) {
            trades_before[static_cast<std::size_t>(i)].push_back(
                static_cast<std::uint64_t>(engine.stats().trades));
            std::vector<RestingOrder> expected;
            for (const Side side : {Side::Buy, Side::Sell}) {
                for (const RestingOrder& order : engine.book().orders(side)) {
                    if (order.agent == view.self()) {
                        expected.push_back(order);
                    }
                }
            }
            std::sort(expected.begin(), expected.end(),
                      [](const RestingOrder& a, const RestingOrder& b) { return a.id < b.id; });
            const std::vector<RestingOrder> seen(view.ownOrders().begin(),
                                                 view.ownOrders().end());
            if (seen != expected) {
                ++own_mismatches;
            }
        };
    }

    REQUIRE(engine.run(kSteps) == EngineStatus::Running);
    REQUIRE(engine.invariantViolation().empty());
    CHECK(own_mismatches == 0);

    // The whole tape, from the sink: seq 1, 2, 3, ... in execution order.
    struct Executed {
        PublicTrade trade;
        equilibrium::TradeRecord record;
    };
    std::vector<Executed> executed;
    for (const auto& step : sink.steps) {
        for (const auto& record : step.trade_records) {
            executed.push_back(
                {PublicTrade{record.seq, step.step, record.price, record.qty, record.aggressor},
                 record});
        }
    }
    REQUIRE(executed.size() == static_cast<std::size_t>(engine.stats().trades));
    REQUIRE(executed.size() > 1000);
    for (std::size_t i = 0; i < executed.size(); ++i) {
        REQUIRE(executed[i].trade.seq == i + 1);
    }

    for (int i = 0; i < 3; ++i) {
        const et::ScriptedAgent& agent = *agents[i];
        const AgentId self{static_cast<std::uint32_t>(i + 1)};
        INFO("agent " << i + 1);
        REQUIRE(agent.views.size() == static_cast<std::size_t>(kSteps));
        REQUIRE(trades_before[static_cast<std::size_t>(i)].size() == static_cast<std::size_t>(kSteps));

        // The tape: exactly the trades of the previous step and of this step so far.
        for (std::int64_t t = 1; t <= kSteps; ++t) {
            const auto index = static_cast<std::size_t>(t - 1);
            const et::SeenView& view = agent.views[index];
            REQUIRE(view.step == t);
            REQUIRE(view.self == self);
            std::vector<PublicTrade> expected;
            for (const Executed& e : executed) {
                if (e.trade.step >= t - 1 && e.trade.seq <= trades_before[static_cast<std::size_t>(i)][index]) {
                    expected.push_back(e.trade);
                }
            }
            const bool same_tape = view.tape == expected;
            REQUIRE(same_tape);
            for (std::size_t k = 1; k < view.own.size(); ++k) {
                REQUIRE(view.own[k - 1].id < view.own[k].id);
            }
        }

        // Fills: each matches its trade, the flags are right, and they add up to the
        // ledger.
        Qty signed_qty = 0;
        equilibrium::Cash signed_cash = 0;
        std::uint64_t last_seq = 0;
        for (const Fill& fill : agent.fills) {
            REQUIRE(fill.seq > last_seq);  // strictly increasing, in execution order
            last_seq = fill.seq;
            const Executed& e = executed[static_cast<std::size_t>(fill.seq - 1)];
            REQUIRE(fill.step == e.trade.step);
            REQUIRE(fill.price == e.record.price);
            REQUIRE(fill.qty == e.record.qty);
            const bool passive = e.record.resting_agent == self;
            REQUIRE(fill.passive == passive);
            REQUIRE((passive || e.record.incoming_agent == self));
            const bool bought = passive ? e.record.aggressor == Side::Sell
                                        : e.record.aggressor == Side::Buy;
            REQUIRE(fill.side == (bought ? Side::Buy : Side::Sell));
            if (!passive) {
                REQUIRE(fill.order_remaining == 0);
            } else if (fill.order_remaining == 0) {
                REQUIRE(!engine.book().find(fill.order).has_value());
            }
            signed_qty += bought ? fill.qty : -fill.qty;
            signed_cash += (bought ? -fill.qty : fill.qty) * fill.price;
        }
        CHECK(!agent.fills.empty());
        CHECK(signed_qty == engine.ledger().inventory(self));
        CHECK(signed_cash == engine.ledger().cash(self));
    }

    // Delivery order: by trade, resting agent first, then the incoming agent.
    REQUIRE(!fill_log.empty());
    for (std::size_t i = 1; i < fill_log.size(); ++i) {
        const auto& prev = fill_log[i - 1];
        const auto& cur = fill_log[i];
        REQUIRE(prev.fill.seq <= cur.fill.seq);
        if (prev.fill.seq == cur.fill.seq) {
            REQUIRE(prev.fill.passive);
            REQUIRE(!cur.fill.passive);
        }
    }
}
