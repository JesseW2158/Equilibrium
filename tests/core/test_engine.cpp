#include "equilibrium/engine.hpp"

#include <catch2/catch_test_macros.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <memory>
#include <string>
#include <vector>

#include "engine_test_agents.hpp"
#include "equilibrium/agents/fixed_spread_maker.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/fundamental_oracle.hpp"
#include "equilibrium/market.hpp"
#include "equilibrium/noise_flow.hpp"
#include "equilibrium/rng.hpp"
#include "equilibrium/types.hpp"

// The three properties everything the project reports rests on (ADR-003, ADR-004):
// exact conservation every step, determinism, and common random numbers. Seeds here
// are small arbitrary numbers, never the evaluation seeds (ADR-006).

namespace et = equilibrium::engine_test;
using equilibrium::Config;
using equilibrium::EngineStatus;
using equilibrium::FixedSpreadMaker;
using equilibrium::MarketGenerator;
using equilibrium::FundamentalOracle;
using equilibrium::NoiseFlow;
using equilibrium::Regime;
using equilibrium::Rng;
using equilibrium::Seat;
using equilibrium::SeatRole;
using equilibrium::SimulationEngine;
using equilibrium::Stream;

namespace {

// Sum of every account's inventory and cash. 3,000 steps of a few thousand shares at
// prices near 10^4 stay far from the int64 range, so a plain sum is exact here.
std::int64_t inventorySum(const SimulationEngine& engine) {
    std::int64_t sum = 0;
    for (std::size_t a = 0; a < engine.ledger().accounts(); ++a) {
        sum += engine.ledger().inventory(equilibrium::AgentId{static_cast<std::uint32_t>(a)});
    }
    return sum;
}

std::int64_t cashSum(const SimulationEngine& engine) {
    std::int64_t sum = 0;
    for (std::size_t a = 0; a < engine.ledger().accounts(); ++a) {
        sum += engine.ledger().cash(equilibrium::AgentId{static_cast<std::uint32_t>(a)});
    }
    return sum;
}

}  // namespace

// Case 1. Threshold fixed before the first run: every population must see more than
// 1,000 trades in 3,000 steps (noise alone sends about 9,000 orders, 30% of them
// market orders), so the test cannot pass on an engine that never trades. The
// narrowest maker (h = 1) must have fills.
TEST_CASE("engine: conservation and invariants hold every step", "[engine]") {
    constexpr std::int64_t kSteps = 3000;
    constexpr std::int64_t kTradeFloor = 1000;
    const std::vector<std::vector<std::int64_t>> populations = {{}, {2}, {1, 2, 4, 8}};

    for (const auto& widths : populations) {
        Config config = et::makeConfig(11, kSteps);
        for (const std::int64_t h : widths) {
            et::addFixedMaker(config, h, 10);
        }
        et::RecordingSink sink;
        SimulationEngine engine(config, &sink);
        INFO("maker seats: " << widths.size());
        REQUIRE(engine.ledger().accounts() == widths.size() + 1);

        for (std::int64_t i = 0; i < kSteps; ++i) {
            REQUIRE(engine.step() == EngineStatus::Running);
            REQUIRE(engine.invariantViolation().empty());
            REQUIRE(engine.ledger().invariantViolation().empty());
            REQUIRE(inventorySum(engine) == 0);
            REQUIRE(cashSum(engine) == 0);
            REQUIRE(engine.status() == EngineStatus::Running);
        }
        REQUIRE(engine.stepsCompleted() == kSteps);
        const auto& stats = engine.stats();
        INFO("trades: " << stats.trades << ", orders: " << stats.orders_submitted);
        CHECK(stats.maker_marketable == 0);
        CHECK(stats.rejected_orders == 0);
        CHECK(stats.rejected_cancels == 0);
        CHECK(stats.trades > kTradeFloor);
        CHECK(stats.noise_orders > 0);
        REQUIRE(sink.steps.size() == static_cast<std::size_t>(kSteps));
        if (!widths.empty()) {
            // The first seat (h = 1 in the four-maker population) took part in trades.
            CHECK(sink.steps.back().agents[1].fills > 0);
        }
    }
}

// Case 2.
TEST_CASE("engine: same seed gives identical output, another seed does not", "[engine]") {
    constexpr std::int64_t kSteps = 2000;
    Config config = et::makeConfig(21, kSteps);
    et::addFixedMaker(config, 2, 10);
    et::addFixedMaker(config, 5, 15);

    et::RecordingSink sink_a;
    et::RecordingSink sink_b;
    SimulationEngine engine_a(config, &sink_a);
    SimulationEngine engine_b(config, &sink_b);
    REQUIRE(engine_a.run(kSteps) == EngineStatus::Running);
    REQUIRE(engine_b.run(kSteps) == EngineStatus::Running);
    REQUIRE(sink_a.steps.size() == static_cast<std::size_t>(kSteps));
    const bool same_snapshots = sink_a.steps == sink_b.steps;
    REQUIRE(same_snapshots);
    REQUIRE(engine_a.stats() == engine_b.stats());
    REQUIRE(engine_a.stats().trades > 0);

    // Attaching a sink must not change anything the engine does.
    SimulationEngine engine_none(config);
    REQUIRE(engine_none.run(kSteps) == EngineStatus::Running);
    REQUIRE(engine_none.stats() == engine_a.stats());
    for (std::uint32_t a = 0; a < 3; ++a) {
        REQUIRE(engine_none.ledger().inventory(equilibrium::AgentId{a}) ==
                engine_a.ledger().inventory(equilibrium::AgentId{a}));
        REQUIRE(engine_none.ledger().cash(equilibrium::AgentId{a}) ==
                engine_a.ledger().cash(equilibrium::AgentId{a}));
    }
    REQUIRE(engine_none.book().orders(equilibrium::Side::Buy) ==
            engine_a.book().orders(equilibrium::Side::Buy));
    REQUIRE(engine_none.book().orders(equilibrium::Side::Sell) ==
            engine_a.book().orders(equilibrium::Side::Sell));
    REQUIRE(engine_none.market().fundamental() == engine_a.market().fundamental());

    Config other = config;
    other.run.seed = 22;
    et::RecordingSink sink_c;
    SimulationEngine engine_c(other, &sink_c);
    REQUIRE(engine_c.run(kSteps) == EngineStatus::Running);
    const bool different = sink_c.steps != sink_a.steps;
    REQUIRE(different);
}

namespace {

struct Path {
    std::vector<double> fundamental;
    std::vector<Regime> regime;
    std::vector<std::int64_t> noise_orders_per_step;  // noise_orders after the step
};

Path runPath(const Config& config, std::int64_t steps) {
    SimulationEngine engine(config);
    Path path;
    for (std::int64_t i = 0; i < steps; ++i) {
        REQUIRE(engine.step() == EngineStatus::Running);
        path.fundamental.push_back(engine.market().fundamental());
        path.regime.push_back(engine.market().regime());
        path.noise_orders_per_step.push_back(engine.stats().noise_orders);
    }
    return path;
}

}  // namespace

// Case 3. The seat assignment must not move the fundamental path, the regime path or
// the number of noise intents of any step (ADR-004).
TEST_CASE("engine: common random numbers across seat assignments", "[engine]") {
    constexpr std::int64_t kSteps = 1500;
    constexpr std::uint64_t kSeed = 31;

    const Config none = et::makeConfig(kSeed, kSteps);
    Config one = none;
    et::addFixedMaker(one, 2);
    Config three = none;
    et::addFixedMaker(three, 1);
    et::addFixedMaker(three, 3);
    et::addFixedMaker(three, 5);

    const Path path_none = runPath(none, kSteps);
    const Path path_one = runPath(one, kSteps);
    const Path path_three = runPath(three, kSteps);

    const bool fundamental_same =
        path_none.fundamental == path_one.fundamental && path_none.fundamental == path_three.fundamental;
    const bool regime_same =
        path_none.regime == path_one.regime && path_none.regime == path_three.regime;
    const bool noise_same = path_none.noise_orders_per_step == path_one.noise_orders_per_step &&
                            path_none.noise_orders_per_step == path_three.noise_orders_per_step;
    REQUIRE(fundamental_same);
    REQUIRE(regime_same);
    REQUIRE(noise_same);

    // Not vacuous: the path moves and visits both regimes.
    REQUIRE(path_none.fundamental.front() != path_none.fundamental.back());
    REQUIRE(std::count(path_none.regime.begin(), path_none.regime.end(), Regime::Stressed) > 0);
    REQUIRE(std::count(path_none.regime.begin(), path_none.regime.end(), Regime::Quiet) > 0);

    // The per-step noise counts are the Noise stream's own: a replica NoiseFlow on the
    // same stream draws the same number of intents at every step.
    NoiseFlow replica(none.noise, Rng::forStream(kSeed, Stream::Noise));
    std::int64_t total = 0;
    for (std::int64_t i = 0; i < kSteps; ++i) {
        total += static_cast<std::int64_t>(replica.drawStep().size());
        REQUIRE(path_three.noise_orders_per_step[static_cast<std::size_t>(i)] == total);
    }

    // A different seed changes the noise counts.
    Config other = none;
    other.run.seed = kSeed + 1;
    REQUIRE(runPath(other, kSteps).noise_orders_per_step != path_none.noise_orders_per_step);
}

// Case 4. 2,000 fair coin flips have a standard error of about 1.1% (0.5 * 0.5 / 2000,
// square-rooted); the band is 40% to 60%, fixed before the first run.
TEST_CASE("engine: maker seats are reshuffled every step", "[engine]") {
    constexpr std::int64_t kSteps = 2000;

    auto runOrders = [&](std::uint64_t seed) {
        Config config = et::makeConfig(seed, kSteps);
        std::vector<int> call_log;
        et::SeatSet seats;
        auto* first = seats.add(SeatRole::Maker, std::make_unique<et::ScriptedAgent>());
        auto* second = seats.add(SeatRole::Maker, std::make_unique<et::ScriptedAgent>());
        first->tag = 1;
        first->call_log = &call_log;
        first->record_views = false;
        second->tag = 2;
        second->call_log = &call_log;
        second->record_views = false;
        SimulationEngine engine(config, seats.factory());
        REQUIRE(engine.run(kSteps) == EngineStatus::Running);
        REQUIRE(first->calls == kSteps);
        REQUIRE(second->calls == kSteps);
        return call_log;
    };

    const std::vector<int> log = runOrders(41);
    REQUIRE(log.size() == static_cast<std::size_t>(2 * kSteps));
    std::int64_t first_goes_first = 0;
    for (std::size_t i = 0; i < log.size(); i += 2) {
        REQUIRE(log[i] != log[i + 1]);  // each maker acts once per step
        if (log[i] == 1) {
            ++first_goes_first;
        }
    }
    INFO("seat 1 acted first in " << first_goes_first << " of " << kSteps << " steps");
    REQUIRE(first_goes_first >= 800);
    REQUIRE(first_goes_first <= 1200);

    REQUIRE(runOrders(41) == log);   // same seed, same orders
    REQUIRE(runOrders(42) != log);   // another seed, other orders
}

// Case 12.
TEST_CASE("engine: makeSeats builds one seat per seat config", "[engine]") {
    Config config = et::makeConfig(51, 100);
    et::addFixedMaker(config, 2, 10);
    et::addFixedMaker(config, 7, 20);

    MarketGenerator market(config.market, Rng::forStream(config.run.seed, Stream::Fundamental));
    const FundamentalOracle oracle(market);

    const std::vector<Seat> seats = equilibrium::makeSeats(config, oracle);
    REQUIRE(seats.size() == 2);
    for (const Seat& seat : seats) {
        REQUIRE(seat.role == SeatRole::Maker);
        REQUIRE(seat.agent != nullptr);
        REQUIRE(dynamic_cast<FixedSpreadMaker*>(seat.agent.get()) != nullptr);
    }

    Config empty = et::makeConfig(51, 100);
    REQUIRE(equilibrium::makeSeats(empty, oracle).empty());
}

// Case 12, second half: the default constructor takes its seats from makeSeats.
TEST_CASE("engine: the default constructor runs a config with seats end to end", "[engine]") {
    Config config = et::makeConfig(52, 500);
    et::addFixedMaker(config, 2, 10);
    et::addFixedMaker(config, 4, 10);
    et::RecordingSink sink;
    SimulationEngine engine(config, &sink);
    REQUIRE(engine.ledger().accounts() == 3);
    REQUIRE(engine.run(500) == EngineStatus::Running);
    REQUIRE(engine.stepsCompleted() == 500);
    REQUIRE(sink.steps.size() == 500);
    REQUIRE(engine.invariantViolation().empty());
    CHECK(engine.stats().trades > 0);
    CHECK(engine.stats().maker_marketable == 0);
    // Both maker accounts exist and at least one of them traded.
    REQUIRE(sink.steps.back().agents.size() == 3);
    CHECK(sink.steps.back().agents[1].fills + sink.steps.back().agents[2].fills > 0);
}
