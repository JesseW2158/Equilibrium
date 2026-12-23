#include "equilibrium/run_summary.hpp"

#include <catch2/catch_approx.hpp>
#include <catch2/catch_test_macros.hpp>

#include <cstddef>
#include <cstdint>
#include <limits>
#include <utility>
#include <vector>

#include "engine_test_agents.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/engine.hpp"
#include "equilibrium/step_sink.hpp"
#include "equilibrium/types.hpp"

namespace et = equilibrium::engine_test;
using equilibrium::AgentId;
using equilibrium::AgentState;
using equilibrium::EngineStatus;
using equilibrium::SimulationEngine;
using equilibrium::StepSnapshot;
using equilibrium::SummaryAccumulator;

namespace {

AgentState state(std::uint32_t id, std::int64_t inventory, std::int64_t cash, double pnl_mid,
                 double pnl_fund, std::int64_t volume, std::int64_t fills) {
    AgentState s;
    s.agent = AgentId{id};
    s.inventory = inventory;
    s.cash = cash;
    s.pnl_mid = pnl_mid;
    s.pnl_fund = pnl_fund;
    s.volume = volume;
    s.fills = fills;
    return s;
}

void feed(SummaryAccumulator& acc, const std::vector<AgentState>& agents) {
    StepSnapshot snap;
    snap.agents = agents;
    acc.onStep(snap);
}

// One step with these prices; returns the largest gap so far.
double gapAfter(SummaryAccumulator& acc, double reference, double fundamental) {
    const std::vector<AgentState> agents{state(0, 0, 0, 0.0, 0.0, 0, 0)};
    StepSnapshot snap;
    snap.agents = agents;
    snap.reference_price = reference;
    snap.fundamental = fundamental;
    acc.onStep(snap);
    return acc.maxReferenceGap();
}

// One account, pnl_fund sequence; returns the max drawdown.
double drawdownOf(const std::vector<double>& pnl) {
    SummaryAccumulator acc;
    for (const double p : pnl) {
        feed(acc, {state(0, 0, 0, 0.0, p, 0, 0)});
    }
    return acc.summaries().at(0).max_drawdown_fund;
}

}  // namespace

TEST_CASE("run summary: the largest reference gap over every step is kept", "[run_summary]") {
    SummaryAccumulator acc;
    CHECK(acc.maxReferenceGap() == 0.0);
    CHECK(gapAfter(acc, 103.0, 100.0) == 3.0);
    CHECK(gapAfter(acc, 95.0, 100.0) == 5.0);  // the absolute value
    CHECK(gapAfter(acc, 101.0, 100.0) == 5.0);
}

TEST_CASE("run summary: a non-finite reference gap is infinity and stays", "[run_summary]") {
    const double inf = std::numeric_limits<double>::infinity();
    const double nan = std::numeric_limits<double>::quiet_NaN();
    for (const auto& [reference, fundamental] :
         {std::pair{nan, 100.0}, std::pair{100.0, nan}, std::pair{inf, 100.0},
          std::pair{100.0, -inf}, std::pair{inf, inf}}) {
        SummaryAccumulator acc;
        CHECK(gapAfter(acc, 102.0, 100.0) == 2.0);
        CHECK(gapAfter(acc, reference, fundamental) == inf);
        CHECK(gapAfter(acc, 100.0, 100.0) == inf);
    }
}

TEST_CASE("run summary: empty before the first step", "[run_summary]") {
    SummaryAccumulator acc;
    CHECK(acc.steps() == 0);
    CHECK(acc.summaries().empty());
}

TEST_CASE("run summary: final values are the last snapshot's", "[run_summary]") {
    SummaryAccumulator acc;
    feed(acc, {state(0, 1, 100, 1.5, 2.5, 7, 2)});
    feed(acc, {state(0, 4, -50, 3.5, 4.5, 20, 5)});
    REQUIRE(acc.steps() == 2);
    REQUIRE(acc.summaries().size() == 1);
    const auto& s = acc.summaries()[0];
    CHECK(s.agent == AgentId{0});
    CHECK(s.final_inventory == 4);
    CHECK(s.final_cash == -50);
    CHECK(s.final_pnl_mid == 3.5);
    CHECK(s.final_pnl_fund == 4.5);
    CHECK(s.volume == 20);  // copied, not summed (7 + 20 would be 27)
    CHECK(s.fills == 5);
}

TEST_CASE("run summary: max drawdown of pnl_fund from a peak that starts at 0",
          "[run_summary]") {
    CHECK(drawdownOf({10, 4, 12, 7}) == 6.0);
    CHECK(drawdownOf({-5, -2, -8}) == 8.0);
    CHECK(drawdownOf({1, 2, 3, 4}) == 0.0);
}

TEST_CASE("run summary: mean squared inventory", "[run_summary]") {
    SummaryAccumulator acc;
    for (const std::int64_t inv : {2, -3, 1}) {
        feed(acc, {state(0, inv, 0, 0.0, 0.0, 0, 0)});
    }
    // (4 + 9 + 1) / 3, checked to a relative 1e-12.
    CHECK(acc.summaries()[0].mean_sq_inventory == Catch::Approx(14.0 / 3.0).epsilon(1e-12));
}

TEST_CASE("run summary: accounts are tracked independently", "[run_summary]") {
    SummaryAccumulator acc;
    feed(acc, {state(0, 1, 0, 0.0, 5.0, 1, 1), state(1, -1, 0, 0.0, -5.0, 1, 1)});
    feed(acc, {state(0, 3, 0, 0.0, 2.0, 3, 2), state(1, -3, 0, 0.0, -2.0, 3, 2)});
    REQUIRE(acc.summaries().size() == 2);
    const auto& a = acc.summaries()[0];
    const auto& b = acc.summaries()[1];
    CHECK(a.agent == AgentId{0});
    CHECK(b.agent == AgentId{1});
    CHECK(a.max_drawdown_fund == 3.0);  // 5 -> 2
    CHECK(b.max_drawdown_fund == 5.0);  // peak 0, then -5
    CHECK(a.mean_sq_inventory == Catch::Approx(5.0).epsilon(1e-12));
    CHECK(b.mean_sq_inventory == Catch::Approx(5.0).epsilon(1e-12));
    CHECK(a.final_inventory == 3);
    CHECK(b.final_inventory == -3);
}

TEST_CASE("run summary: engine run agrees with the ledger", "[run_summary]") {
    constexpr std::int64_t kSteps = 400;
    equilibrium::Config config = et::makeConfig(7, kSteps);
    et::addFixedMaker(config, 2, 10);
    SummaryAccumulator acc;
    SimulationEngine engine(config, &acc);
    REQUIRE(engine.run(kSteps) == EngineStatus::Running);

    CHECK(acc.steps() == engine.stepsCompleted());
    REQUIRE(acc.summaries().size() == engine.ledger().accounts());
    std::int64_t inventory_sum = 0;
    std::int64_t cash_sum = 0;
    for (std::size_t a = 0; a < acc.summaries().size(); ++a) {
        const auto& s = acc.summaries()[a];
        const AgentId id{static_cast<std::uint32_t>(a)};
        CHECK(s.agent == id);
        CHECK(s.final_inventory == engine.ledger().inventory(id));
        CHECK(s.final_cash == engine.ledger().cash(id));
        CHECK(s.max_drawdown_fund >= 0.0);
        CHECK(s.mean_sq_inventory >= 0.0);
        inventory_sum += s.final_inventory;
        cash_sum += s.final_cash;
    }
    CHECK(inventory_sum == 0);
    CHECK(cash_sum == 0);
    CHECK(acc.summaries()[1].fills > 0);
}
