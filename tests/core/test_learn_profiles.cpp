#include "equilibrium/learn/frozen.hpp"
#include "equilibrium/learn/payoff.hpp"
#include "equilibrium/learn/run.hpp"
#include "equilibrium/learn/strategy_grid.hpp"

#include <catch2/catch_test_macros.hpp>

#include <cstddef>
#include <cstdint>
#include <variant>
#include <vector>

#include "equilibrium/engine.hpp"
#include "equilibrium/rng.hpp"
#include "equilibrium/run_summary.hpp"
#include "learn_test_config.hpp"

// strategyAt, payoff and clipping, drawProfile, profileConfigs and runSummaries (ADR-011
// s1, s2, s8). The expected quote parameters are spelt out here, not taken from strategyAt.

using equilibrium::AgentSummary;
using equilibrium::ClipCounts;
using equilibrium::CompetitiveDealerConfig;
using equilibrium::Config;
using equilibrium::PayoffEstimator;
using equilibrium::Placement;
using equilibrium::Rng;
using equilibrium::Stream;
namespace lt = equilibrium::learn_test;

namespace {

struct Row {
    Placement placement;
    double s;
    double f;
};

const std::vector<Row> kGrid = {
    {Placement::Improve, 1, 0}, {Placement::Improve, 1, 1}, {Placement::Improve, 4, 0},
    {Placement::Improve, 4, 1}, {Placement::Join, 1, 0},    {Placement::Join, 1, 1},
    {Placement::Join, 4, 0},    {Placement::Join, 4, 1},    {Placement::Behind, 1, 0},
    {Placement::Behind, 1, 1},  {Placement::Behind, 4, 0},  {Placement::Behind, 4, 1}};

// config with run.seed set and seat `seat` given row k's parameters.
void setRow(Config& config, std::size_t seat, std::size_t k) {
    auto& d = std::get<CompetitiveDealerConfig>(config.seats.at(seat));
    d.placement = kGrid[k].placement;
    d.skew_multiplier = kGrid[k].s;
    d.floor_multiplier = kGrid[k].f;
}

}  // namespace

TEST_CASE("strategyAt covers the 12 strategies once each in index order", "[learn]") {
    static_assert(equilibrium::kNumStrategies == 12);
    REQUIRE(kGrid.size() == 12);
    for (std::size_t k = 0; k < 12; ++k) {
        const auto p = equilibrium::strategyAt(k);
        CHECK(p.placement == kGrid[k].placement);
        CHECK(p.skew_multiplier == kGrid[k].s);
        CHECK(p.floor_multiplier == kGrid[k].f);
    }
}

TEST_CASE("withStrategy replaces only the three quote parameters", "[learn]") {
    CompetitiveDealerConfig base = lt::dealer();
    base.quote_qty = 17;
    base.horizon_steps = 23;
    CompetitiveDealerConfig expected = base;
    expected.placement = Placement::Behind;
    expected.skew_multiplier = 4.0;
    expected.floor_multiplier = 0.0;
    CHECK(equilibrium::withStrategy(base, equilibrium::strategyAt(10)) == expected);
}

TEST_CASE("payoff: PnlFund and Edge less eta times mean squared inventory", "[learn]") {
    AgentSummary seat;
    seat.final_pnl_fund = 100.0;
    seat.edge_fund = 40.0;
    seat.mean_sq_inventory = 10.0;
    CHECK(equilibrium::payoff(seat, PayoffEstimator::PnlFund, 2.0) == 80.0);
    CHECK(equilibrium::payoff(seat, PayoffEstimator::Edge, 2.0) == 20.0);
    CHECK(equilibrium::payoff(seat, PayoffEstimator::PnlFund, 0.0) == 100.0);
    CHECK(equilibrium::payoff(seat, PayoffEstimator::Edge, 0.0) == 40.0);
}

TEST_CASE("scaledPayoff clamps to [-1, 1] and counts evaluations and clips by sign", "[learn]") {
    ClipCounts counts;
    CHECK(equilibrium::scaledPayoff(2.0, 4.0, counts) == 0.5);
    CHECK(equilibrium::scaledPayoff(4.0, 4.0, counts) == 1.0);    // exactly S: not a clip
    CHECK(equilibrium::scaledPayoff(-4.0, 4.0, counts) == -1.0);  // exactly -S: not a clip
    CHECK(counts == ClipCounts{3, 0, 0});
    CHECK(equilibrium::scaledPayoff(10.0, 4.0, counts) == 1.0);
    CHECK(equilibrium::scaledPayoff(-12.0, 4.0, counts) == -1.0);
    CHECK(equilibrium::scaledPayoff(-5.0, 4.0, counts) == -1.0);
    CHECK(counts == ClipCounts{6, 1, 2});
}

TEST_CASE("drawProfile is one categorical draw per seat from Stream FrozenProfile", "[learn]") {
    static_assert(static_cast<int>(Stream::FrozenProfile) == 8);
    static_assert(static_cast<int>(Stream::JointSample) == 9);
    std::vector<double> a(12, 1.0);  // unnormalised weights
    std::vector<double> b(12, 0.0);
    b[3] = 2.0;
    b[7] = 6.0;
    const std::vector<std::size_t> seats{1, 3};
    const std::vector<std::vector<double>> mixes{a, b};
    int b_sevens = 0;
    for (std::uint64_t seed = 100; seed < 300; ++seed) {
        const auto profile = equilibrium::drawProfile(seats, mixes, seed);
        REQUIRE(profile.size() == 2);
        CHECK(profile == equilibrium::drawProfile(seats, mixes, seed));
        Rng ra = Rng::forStream(seed, Stream::FrozenProfile, 1);
        Rng rb = Rng::forStream(seed, Stream::FrozenProfile, 3);
        CHECK(profile[0] == ra.categorical(a));
        CHECK(profile[1] == rb.categorical(b));
        CHECK((profile[1] == 3 || profile[1] == 7));
        b_sevens += profile[1] == 7 ? 1 : 0;
    }
    CHECK(b_sevens > 100);  // about 150 of 200
}

TEST_CASE("drawProfile: one seat's draw does not depend on another seat's mix", "[learn]") {
    const std::vector<std::size_t> seats{1, 3};
    std::vector<double> uniform(12, 1.0);
    std::vector<double> point(12, 0.0);
    point[0] = 1.0;
    const std::vector<std::vector<double>> one{uniform, uniform};
    const std::vector<std::vector<double>> two{point, uniform};
    for (std::uint64_t seed = 1; seed <= 100; ++seed) {
        const auto x = equilibrium::drawProfile(seats, one, seed);
        const auto y = equilibrium::drawProfile(seats, two, seed);
        CHECK(y[0] == 0);
        CHECK(x[1] == y[1]);
    }
}

TEST_CASE("profileConfigs: played profile first, then learner-major and k-minor", "[learn]") {
    const Config base = lt::base(7, 60);
    const std::vector<std::size_t> profile{5, 9};
    const auto configs = equilibrium::profileConfigs(base, lt::kSeats, profile, 4321);
    REQUIRE(configs.size() == 1 + 12 * 2);

    Config played = base;
    played.run.seed = 4321;
    setRow(played, 1, 5);
    setRow(played, 3, 9);
    CHECK(configs[0] == played);

    for (std::size_t i = 0; i < 2; ++i) {
        for (std::size_t k = 0; k < 12; ++k) {
            Config expected = played;
            setRow(expected, lt::kSeats[i], k);
            CHECK(configs[1 + 12 * i + k] == expected);
        }
    }
    CHECK(configs[1 + 5] == configs[0]);
    CHECK(configs[1 + 12 + 9] == configs[0]);
}

TEST_CASE("runSummaries equals a direct engine run with a summary accumulator", "[learn]") {
    const Config config = lt::base(31, 200);
    equilibrium::SummaryAccumulator summary;
    equilibrium::SimulationEngine engine(config, &summary);
    const auto status = engine.run(config.run.steps);

    const equilibrium::RunOutcome outcome = equilibrium::runSummaries(config);
    CHECK(outcome.status == status);
    CHECK(outcome.stats == engine.stats());
    CHECK(outcome.summaries == summary.summaries());
    REQUIRE(outcome.summaries.size() == config.seats.size() + 1);
    CHECK(outcome.stats.trades > 0);
    CHECK(outcome == equilibrium::runSummaries(config));
}
