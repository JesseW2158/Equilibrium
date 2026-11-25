#include "equilibrium/engine.hpp"

#include <catch2/catch_test_macros.hpp>

#include <cstddef>
#include <cstdint>
#include <memory>
#include <utility>
#include <vector>

#include "engine_test_agents.hpp"
#include "equilibrium/agent.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/fundamental_oracle.hpp"
#include "equilibrium/types.hpp"

// Common random numbers under a same-count seat swap (ADR-003, ADR-004): changing one
// seat's parameters, without changing the number of seats, must leave the fundamental
// path, the maker-phase call order and the arrival-slot order unchanged. Phase 4 pairs
// makers on the same seed on exactly this property. The seed is a small arbitrary
// number, never an evaluation seed (ADR-006).

namespace et = equilibrium::engine_test;
using equilibrium::Agent;
using equilibrium::AgentAction;
using equilibrium::BookView;
using equilibrium::Config;
using equilibrium::EngineStatus;
using equilibrium::Fill;
using equilibrium::Seat;
using equilibrium::SeatRole;
using equilibrium::SimulationEngine;

namespace {

// One act() call as the test sees it.
struct Call {
    std::int64_t step = 0;
    int tag = 0;
    // For a trader: how many noise slots had been played since the start of the run
    // when this trader's slot came up (EngineStats counters are cumulative). Equal
    // across runs only if every trader slot sits at the same position among the noise
    // slots at every step. 0 for a maker.
    std::int64_t noise_before = 0;

    bool operator==(const Call&) const = default;
};

struct Shared {
    std::vector<Call> maker_calls;    // maker phase, in call order
    std::vector<Call> trader_calls;   // arrival phase, trader slots, in call order
    std::int64_t agent_orders = 0;    // orders returned by every wrapped agent so far
    const SimulationEngine* engine = nullptr;
};

// Forwards to a real maker, counting its orders and logging each call.
class LoggingMaker final : public Agent {
public:
    LoggingMaker(std::unique_ptr<Agent> inner, int tag, Shared* shared)
        : inner_(std::move(inner)), tag_(tag), shared_(shared) {}

    AgentAction act(const BookView& view) override {
        shared_->maker_calls.push_back(Call{view.step(), tag_, 0});
        AgentAction action = inner_->act(view);
        shared_->agent_orders += static_cast<std::int64_t>(action.orders.size());
        return action;
    }

    void onFill(const Fill& fill) override { inner_->onFill(fill); }

private:
    std::unique_ptr<Agent> inner_;
    int tag_;
    Shared* shared_;
};

// A trader that never trades; it only reports where its slot fell.
class SlotProbe final : public Agent {
public:
    SlotProbe(int tag, Shared* shared) : tag_(tag), shared_(shared) {}

    AgentAction act(const BookView& view) override {
        const equilibrium::EngineStats& stats = shared_->engine->stats();
        // Every noise slot played so far was either submitted or dropped; every other
        // submitted order came from a wrapped agent, whose orders we counted.
        const std::int64_t noise_before = stats.orders_submitted + stats.noise_dropped_price -
                                          shared_->agent_orders;
        shared_->trader_calls.push_back(Call{view.step(), tag_, noise_before});
        return AgentAction{};
    }

    void onFill(const Fill&) override {}

private:
    int tag_;
    Shared* shared_;
};

struct RunResult {
    std::vector<double> fundamental;
    std::vector<Call> maker_calls;
    std::vector<Call> trader_calls;
    equilibrium::EngineStats stats;
    std::int64_t seat1_fills = 0;
};

constexpr int kTraders = 3;

RunResult runWith(std::int64_t seat1_half_spread, std::uint64_t seed, std::int64_t steps) {
    Config config = et::makeConfig(seed, steps);
    et::addFixedMaker(config, seat1_half_spread, 10);
    et::addFixedMaker(config, 3, 10);

    Shared shared;
    const equilibrium::SeatFactory factory = [&](const equilibrium::FundamentalOracle& oracle) {
        std::vector<Seat> built = equilibrium::makeSeats(config, oracle);
        std::vector<Seat> seats;
        int tag = 1;
        for (Seat& seat : built) {
            seats.push_back(Seat{SeatRole::Maker, std::make_unique<LoggingMaker>(
                                                      std::move(seat.agent), tag++, &shared)});
        }
        for (int i = 0; i < kTraders; ++i) {
            seats.push_back(Seat{SeatRole::Trader, std::make_unique<SlotProbe>(100 + i, &shared)});
        }
        return seats;
    };

    et::RecordingSink sink;
    SimulationEngine engine(config, factory, &sink);
    shared.engine = &engine;
    REQUIRE(engine.run(steps) == EngineStatus::Running);
    REQUIRE(sink.steps.size() == static_cast<std::size_t>(steps));

    RunResult result;
    for (const et::RecordedStep& step : sink.steps) {
        result.fundamental.push_back(step.fundamental);
    }
    result.maker_calls = std::move(shared.maker_calls);
    result.trader_calls = std::move(shared.trader_calls);
    result.stats = engine.stats();
    result.seat1_fills = sink.steps.back().agents[1].fills;
    return result;
}

}  // namespace

// Threshold fixed before the first run: all three properties must be exactly equal at
// every step (they are draws from streams that never see the book), and the runs must
// diverge (different trade counts and different fills for seat 1), so equality is not
// the result of two identical runs.
TEST_CASE("engine: same-count seat swap leaves every random draw unchanged", "[engine][crn]") {
    constexpr std::int64_t kSteps = 1500;
    constexpr std::uint64_t kSeed = 61;

    const RunResult a = runWith(2, kSeed, kSteps);
    const RunResult b = runWith(5, kSeed, kSteps);

    // Not vacuous: the books and trades really differ.
    INFO("trades " << a.stats.trades << " vs " << b.stats.trades << ", seat 1 fills "
                   << a.seat1_fills << " vs " << b.seat1_fills);
    REQUIRE(a.stats.trades > 0);
    REQUIRE(b.stats.trades > 0);
    REQUIRE(a.stats.trades != b.stats.trades);
    REQUIRE(a.seat1_fills != b.seat1_fills);
    REQUIRE(a.stats.maker_marketable == 0);
    REQUIRE(b.stats.maker_marketable == 0);

    // Each phase was observed at every step.
    REQUIRE(a.maker_calls.size() == static_cast<std::size_t>(2 * kSteps));
    REQUIRE(a.trader_calls.size() == static_cast<std::size_t>(kTraders * kSteps));

    // (a) the fundamental path.
    const bool fundamental_same = a.fundamental == b.fundamental;
    REQUIRE(fundamental_same);
    REQUIRE(a.fundamental.front() != a.fundamental.back());

    // (b) the maker-phase call order.
    const bool maker_same = a.maker_calls == b.maker_calls;
    REQUIRE(maker_same);
    bool seat1_first_seen = false;
    bool seat2_first_seen = false;
    for (std::size_t i = 0; i < a.maker_calls.size(); i += 2) {
        (a.maker_calls[i].tag == 1 ? seat1_first_seen : seat2_first_seen) = true;
    }
    REQUIRE(seat1_first_seen);  // the order really varies
    REQUIRE(seat2_first_seen);

    // (c) the arrival-slot order: which trader sits at which position among the noise
    // slots, at every step.
    const bool slots_same = a.trader_calls == b.trader_calls;
    REQUIRE(slots_same);
    // Not vacuous: the traders' order changes between steps, and noise slots fall both
    // between two traders' slots (a gap) and not (no gap) at some steps.
    bool trader_order_varies = false;
    bool gap_seen = false;
    bool no_gap_seen = false;
    for (std::size_t i = 0; i + kTraders <= a.trader_calls.size(); i += kTraders) {
        trader_order_varies =
            trader_order_varies || a.trader_calls[i].tag != a.trader_calls[0].tag;
        for (std::size_t j = i + 1; j < i + kTraders; ++j) {
            const bool gap = a.trader_calls[j].noise_before != a.trader_calls[j - 1].noise_before;
            (gap ? gap_seen : no_gap_seen) = true;
        }
    }
    REQUIRE(trader_order_varies);
    REQUIRE(gap_seen);
    REQUIRE(no_gap_seen);
}
