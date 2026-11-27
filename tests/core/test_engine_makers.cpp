#include "equilibrium/engine.hpp"

#include <catch2/catch_test_macros.hpp>

#include <cmath>
#include <cstddef>
#include <cstdint>
#include <vector>

#include "engine_test_agents.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/order_book.hpp"
#include "equilibrium/types.hpp"

// Phase 4a engine tests (ADR-009 s9): many maker seats, and the front of the queue between
// two real FixedSpreadMaker seats. Seeds are small arbitrary numbers, never evaluation seeds.

namespace et = equilibrium::engine_test;
using equilibrium::AgentId;
using equilibrium::Config;
using equilibrium::EngineStatus;
using equilibrium::InformedTraderConfig;
using equilibrium::InstitutionalTraderConfig;
using equilibrium::Side;
using equilibrium::SimulationEngine;

namespace {

// F's four trader seats (configs/phase3_f.json), first, then the makers (ADR-009 s3).
void addFieldTraders(Config& config) {
    for (const std::int64_t lag : {0, 5, 20}) {
        InformedTraderConfig informed;
        informed.entry_threshold_ticks = 3.0;
        informed.exit_threshold_ticks = 1.0;
        informed.inventory_cap = 10'000;
        informed.order_qty = 10;
        informed.lag_steps = lag;
        informed.max_participation = 0.5;
        et::addInformed(config, informed);
    }
    InstitutionalTraderConfig inst;
    inst.parent_qty = 500;
    inst.duration_steps = 100;
    inst.slices = 10;
    inst.gap_steps = 400;
    inst.limit_offset_ticks = 10.0;
    et::addInstitutional(config, inst);
}

}  // namespace

// Many seats. The thresholds are exact: invariantViolation() empty after every step,
// maker_marketable, rejected_orders and rejected_cancels all 0, status Running. Non-vacuous:
// more than 1,000 trades per run (noise alone sends about 4,000 orders in 2,000 steps).
TEST_CASE("engine: 16 maker seats plus F's traders keep every invariant", "[engine][makers]") {
    constexpr std::int64_t kSteps = 2000;
    const std::vector<std::int64_t> widths = {1, 2, 3, 4, 5, 6, 8, 10,
                                              12, 16, 20, 1, 2, 4, 8, 3};
    REQUIRE(widths.size() == 16);
    for (const std::uint64_t seed : {71ULL, 72ULL, 73ULL}) {
        Config config = et::makeConfig(seed, kSteps);
        config.noise.arrival_rate = 2.0;
        config.noise.lifetime_mean_steps = 30.0;
        addFieldTraders(config);
        for (const std::int64_t w : widths) {
            et::addFixedMaker(config, w, 10);
        }
        REQUIRE(config.seats.size() == 20);
        REQUIRE(equilibrium::validate(config).empty());

        SimulationEngine engine(config);
        for (std::int64_t i = 0; i < kSteps; ++i) {
            REQUIRE(engine.step() == EngineStatus::Running);
            const std::string violation = engine.invariantViolation();
            INFO("seed " << seed << " step " << i + 1 << ": " << violation);
            REQUIRE(violation.empty());
        }
        const auto& stats = engine.stats();
        INFO("seed " << seed << " trades " << stats.trades);
        CHECK(stats.maker_marketable == 0);
        CHECK(stats.rejected_orders == 0);
        CHECK(stats.rejected_cancels == 0);
        CHECK(engine.status() == EngineStatus::Running);
        CHECK(stats.trades > 1000);
    }
}

// Queue front, (a) priority. Two real FixedSpreadMaker seats at half-spread 2, quote_qty 10,
// no arrivals (arrival_rate 0, no traders), so the end-of-step book is the after-maker book.
// Each maker centres on the other's quotes, so they usually but not always share prices;
// each statistic is conditioned on steps where the best level of that side holds exactly 2
// orders (both makers at the same best price). Identification: RestingOrder::agent.
// Fixed before the first run:
//   steps = 2,000; minimum qualifying steps per side n_min = 1,500;
//   band for maker 1's share of "first in time priority": 0.5 +/- 4 * sqrt(0.25 / n_min)
//   = 0.5 +/- 4 * 0.01291 = 0.5 +/- 0.0516, i.e. [0.448, 0.552].
// (Seat 1 and seat 2 are reshuffled every step, ADR-003, so the first to act, who ends up
// first in the queue on both sides, is a fair coin.)
TEST_CASE("engine: two makers at one price share the front of the queue", "[engine][makers]") {
    constexpr std::int64_t kSteps = 2000;
    constexpr std::int64_t kMinQualifying = 1500;
    const double band = 4.0 * std::sqrt(0.25 / static_cast<double>(kMinQualifying));

    Config config = et::makeConfig(81, kSteps);
    config.noise.arrival_rate = 0.0;
    et::addFixedMaker(config, 2, 10);  // AgentId 1
    et::addFixedMaker(config, 2, 10);  // AgentId 2
    REQUIRE(equilibrium::validate(config).empty());
    SimulationEngine engine(config);

    std::int64_t bid_qualifying = 0;
    std::int64_t bid_first_is_one = 0;
    std::int64_t ask_qualifying = 0;
    std::int64_t ask_first_is_one = 0;
    for (std::int64_t i = 0; i < kSteps; ++i) {
        REQUIRE(engine.step() == EngineStatus::Running);
        for (const Side side : {Side::Buy, Side::Sell}) {
            const auto level = engine.book().depth(side, 1);
            if (level.empty() || level[0].orders != 2) {
                continue;
            }
            const auto queue = engine.book().orders(side);
            REQUIRE(queue.size() >= 2);
            REQUIRE(queue[0].price == queue[1].price);
            REQUIRE(queue[0].agent != queue[1].agent);
            const bool one_first = queue[0].agent == AgentId{1};
            if (side == Side::Buy) {
                ++bid_qualifying;
                bid_first_is_one += one_first ? 1 : 0;
            } else {
                ++ask_qualifying;
                ask_first_is_one += one_first ? 1 : 0;
            }
        }
    }
    REQUIRE(bid_qualifying >= kMinQualifying);
    REQUIRE(ask_qualifying >= kMinQualifying);
    const double bid_share =
        static_cast<double>(bid_first_is_one) / static_cast<double>(bid_qualifying);
    const double ask_share =
        static_cast<double>(ask_first_is_one) / static_cast<double>(ask_qualifying);
    INFO("bid: " << bid_first_is_one << " of " << bid_qualifying << ", ask: " << ask_first_is_one
                 << " of " << ask_qualifying);
    CHECK(std::abs(bid_share - 0.5) <= band);
    CHECK(std::abs(ask_share - 0.5) <= band);
}

// Queue front, (b) fills. Noise p_market = 1 (market orders only, so no noise limit orders
// rest), arrival_rate 1.0, two makers at half-spread 2 with quote_qty 100 and 101 (the noise
// size is lognormal with mean about 11 shares), so the makers are the only resting liquidity.
// Qualifying step: exactly one trade in the step, and after the step the level at the trade
// price (on the side that was hit) still holds both makers' orders, i.e. the two shared that
// price. The resting_agent of that trade is the maker at the front.
// Fixed before the first run:
//   steps = 5,000; the chance of exactly one arrival in a step is 1 * e^-1 = 0.368, so about
//   1,800 qualifying steps are expected; minimum n_min = 1,000;
//   band for each maker's share: 0.5 +/- 4 * sqrt(0.25 / 1,000) = 0.5 +/- 4 * 0.01581
//   = 0.5 +/- 0.0632, i.e. [0.437, 0.563].
TEST_CASE("engine: a market order at a shared price fills either maker with equal chance",
          "[engine][makers]") {
    constexpr std::int64_t kSteps = 5000;
    constexpr std::int64_t kMinQualifying = 1000;
    const double band = 4.0 * std::sqrt(0.25 / static_cast<double>(kMinQualifying));

    Config config = et::makeConfig(82, kSteps);
    config.noise.arrival_rate = 1.0;
    config.noise.p_market = 1.0;
    et::addFixedMaker(config, 2, 100);  // AgentId 1
    et::addFixedMaker(config, 2, 101);  // AgentId 2
    REQUIRE(equilibrium::validate(config).empty());

    et::RecordingSink sink;
    SimulationEngine engine(config, &sink);
    std::int64_t qualifying = 0;
    std::int64_t filled_one = 0;
    std::int64_t filled_two = 0;
    for (std::int64_t i = 0; i < kSteps; ++i) {
        REQUIRE(engine.step() == EngineStatus::Running);
        const auto& step = sink.steps.back();
        if (step.trade_records.size() != 1) {
            continue;
        }
        const auto& trade = step.trade_records[0];
        const Side hit = trade.aggressor == Side::Buy ? Side::Sell : Side::Buy;
        const auto level = engine.book().depth(hit, 1);
        if (level.empty() || level[0].price != trade.price || level[0].orders != 2) {
            continue;
        }
        ++qualifying;
        filled_one += trade.resting_agent == AgentId{1} ? 1 : 0;
        filled_two += trade.resting_agent == AgentId{2} ? 1 : 0;
    }
    REQUIRE(qualifying >= kMinQualifying);
    // Each maker's share is counted on its own (resting_agent), so a fill by neither would show.
    CHECK(filled_one + filled_two == qualifying);
    const double share_one = static_cast<double>(filled_one) / static_cast<double>(qualifying);
    const double share_two = static_cast<double>(filled_two) / static_cast<double>(qualifying);
    INFO("maker 1 filled in " << filled_one << " and maker 2 in " << filled_two << " of "
                              << qualifying << " qualifying steps");
    CHECK(std::abs(share_one - 0.5) <= band);
    CHECK(std::abs(share_two - 0.5) <= band);
}
