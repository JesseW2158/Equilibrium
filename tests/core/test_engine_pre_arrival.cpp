#include "equilibrium/engine.hpp"

#include <catch2/catch_test_macros.hpp>

#include <cstddef>
#include <cstdint>
#include <memory>
#include <vector>

#include "engine_test_agents.hpp"
#include "equilibrium/agent.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/order_book.hpp"
#include "equilibrium/types.hpp"

// ADR-010 s1: the public pre-arrival reference series. pre_arrival_ref[t] is the
// reference price after every maker has acted in step t and before any arrival.

namespace et = equilibrium::engine_test;
using equilibrium::AgentAction;
using equilibrium::BookView;
using equilibrium::Config;
using equilibrium::EngineStatus;
using equilibrium::OrderRequest;
using equilibrium::OrderType;
using equilibrium::Price;
using equilibrium::RestingOrder;
using equilibrium::SeatRole;
using equilibrium::Side;
using equilibrium::SimulationEngine;

namespace {

// Cancel everything resting and quote both sides.
AgentAction requote(const BookView& view, Price bid, Price ask, equilibrium::Qty qty) {
    AgentAction action;
    for (const RestingOrder& own : view.ownOrders()) {
        action.cancels.push_back(own.id);
    }
    action.orders.push_back(OrderRequest{Side::Buy, OrderType::Limit, bid, qty});
    action.orders.push_back(OrderRequest{Side::Sell, OrderType::Limit, ask, qty});
    return action;
}

}  // namespace

// One scripted maker quoting 9,990 / 10,010 every step, one trader that in its call c
// (step c + 1) rests a bid at 9,991 + c, and (almost) no noise. After the maker phase of
// step t the best bid is 9,991 + (t - 2) for t >= 2 (the trader's bid of step t - 1), and
// 9,990 for t = 1; the best ask is 10,010. The trader's own act moves the book after the
// value is recorded, so the maker of step t + 1 sees a different reference.
TEST_CASE("engine: pre_arrival_ref is the reference between the maker and arrival phases",
          "[engine][pre_arrival]") {
    constexpr std::int64_t kSteps = 12;
    Config config = et::makeConfig(71, kSteps);
    config.noise.arrival_rate = 1e-9;

    et::SeatSet seats;
    auto* maker = seats.add(
        SeatRole::Maker, std::make_unique<et::ScriptedAgent>([](const BookView& view, std::int64_t) {
            return requote(view, 9'990, 10'010, 5);
        }));
    auto* trader = seats.add(
        SeatRole::Trader, std::make_unique<et::ScriptedAgent>([](const BookView&, std::int64_t call) {
            return et::oneOrder(Side::Buy, OrderType::Limit, 9'991 + call, 1);
        }));

    et::RecordingSink sink;
    SimulationEngine engine(config, seats.factory(), &sink);
    REQUIRE(engine.run(kSteps) == EngineStatus::Running);
    REQUIRE(engine.stats().noise_orders == 0);  // the analytic values below assume no noise
    REQUIRE(sink.steps.size() == static_cast<std::size_t>(kSteps));

    for (std::int64_t t = 1; t <= kSteps; ++t) {
        const double best_bid = t == 1 ? 9'990.0 : 9'991.0 + static_cast<double>(t - 2);
        const double expected = (best_bid + 10'010.0) / 2.0;
        INFO("step " << t);
        CHECK(sink.steps[static_cast<std::size_t>(t - 1)].pre_arrival_ref == expected);
        // The trader acts right after the makers and nothing else moves the book, so its
        // own view of the reference is the recorded value.
        CHECK(trader->views[static_cast<std::size_t>(t - 1)].reference == expected);
        // The reference at the end of the step differs: the trader's bid has moved it.
        CHECK(sink.steps[static_cast<std::size_t>(t - 1)].reference_price != expected);
        if (t < kSteps) {
            // ... and the next maker sees that later value, not the recorded one.
            CHECK(maker->views[static_cast<std::size_t>(t)].reference != expected);
            CHECK(maker->views[static_cast<std::size_t>(t)].reference ==
                  sink.steps[static_cast<std::size_t>(t - 1)].reference_price);
        }
    }
}

TEST_CASE("engine: every agent sees the same pre-arrival series in a step, current step excluded",
          "[engine][pre_arrival]") {
    constexpr std::int64_t kSteps = 40;
    Config config = et::makeConfig(72, kSteps);

    et::SeatSet seats;
    std::vector<et::ScriptedAgent*> agents;
    const auto quoter = [](const BookView& view, std::int64_t call) {
        return requote(view, 9'990 - call % 3, 10'010 + call % 5, 5);
    };
    for (int i = 0; i < 3; ++i) {
        agents.push_back(
            seats.add(SeatRole::Maker, std::make_unique<et::ScriptedAgent>(quoter)));
    }
    const auto nudger = [](const BookView&, std::int64_t call) {
        return et::oneOrder(Side::Buy, OrderType::Limit, 9'985 + call % 7, 2);
    };
    for (int i = 0; i < 2; ++i) {
        agents.push_back(
            seats.add(SeatRole::Trader, std::make_unique<et::ScriptedAgent>(nudger)));
    }

    et::RecordingSink sink;
    SimulationEngine engine(config, seats.factory(), &sink);
    REQUIRE(engine.run(kSteps) == EngineStatus::Running);

    for (const et::ScriptedAgent* agent : agents) {
        REQUIRE(agent->views.size() == static_cast<std::size_t>(kSteps));
    }
    for (std::int64_t t = 1; t <= kSteps; ++t) {
        const std::size_t index = static_cast<std::size_t>(t - 1);
        std::vector<double> expected;  // steps 1..t-1 from the sink
        for (std::size_t s = 0; s < index; ++s) {
            expected.push_back(sink.steps[s].pre_arrival_ref);
        }
        for (const et::ScriptedAgent* agent : agents) {
            INFO("step " << t << ", agent " << agent->views[index].self.value);
            CHECK(agent->views[index].step == t);
            CHECK(agent->views[index].pre_arrival_refs.size() == index);  // never step t
            CHECK(agent->views[index].pre_arrival_refs == expected);
        }
    }
    // Step 1: empty for everyone.
    for (const et::ScriptedAgent* agent : agents) {
        CHECK(agent->views[0].pre_arrival_refs.empty());
    }
}
