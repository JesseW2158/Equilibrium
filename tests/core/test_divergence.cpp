// The divergence rule (ADR-011 s3, s8): what runSummaries measures and what diverged() says.
#include <catch2/catch_test_macros.hpp>

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <limits>
#include <variant>

#include "dealer_export.hpp"
#include "diverge_fixture.hpp"
#include "equilibrium/agents/competitive_dealer.hpp"
#include "equilibrium/engine.hpp"
#include "equilibrium/learn/run.hpp"
#include "equilibrium/learn/strategy_grid.hpp"
#include "equilibrium/step_sink.hpp"
#include "learn_test_config.hpp"

using equilibrium::CompetitiveDealerConfig;
using equilibrium::Config;
using equilibrium::DealerDiagnostics;
using equilibrium::RunOutcome;
namespace dt = equilibrium::diverge_test;

namespace {

// The largest |reference price - fundamental|, seen by a sink of its own.
struct GapSink final : equilibrium::StepSink {
    double largest = 0.0;
    void onStep(const equilibrium::StepSnapshot& s) override {
        largest = std::max(largest, std::abs(s.reference_price - s.fundamental));
    }
};

// Checks runSummaries' three fields against an engine run of the same config, whose dealers'
// diagnostics are collected the way the plain runner does it. Returns the outcome.
RunOutcome checkAgainstEngine(const Config& config) {
    const RunOutcome outcome = equilibrium::runSummaries(config);

    GapSink sink;
    equilibrium::runner::DealerSeatCollector collector(config);
    equilibrium::SimulationEngine engine(config, collector.factory(), &sink);
    REQUIRE(engine.run(config.run.steps) == outcome.status);
    std::int64_t violations = 0;
    bool consistent = true;
    for (const auto& report : collector.collect()) {
        violations += report.diagnostics.builder_violations;
        consistent = consistent && report.estimators_consistent;
    }
    CHECK(outcome.max_reference_gap == sink.largest);
    CHECK(outcome.builder_violations == violations);
    CHECK(outcome.consistent == consistent);
    return outcome;
}

}  // namespace

TEST_CASE("diverged: a gap above 1000 ticks or a non-finite one", "[divergence]") {
    CHECK(equilibrium::kMaxReferenceGapTicks == 1000.0);
    const auto with = [](double gap) {
        RunOutcome run;
        run.max_reference_gap = gap;
        return equilibrium::diverged(run);
    };
    CHECK_FALSE(with(0.0));
    CHECK_FALSE(with(1000.0));
    CHECK(with(std::nextafter(1000.0, 2000.0)));
    CHECK(with(std::numeric_limits<double>::quiet_NaN()));
    CHECK(with(std::numeric_limits<double>::infinity()));
}

TEST_CASE("diverged: a builder violation or an inconsistent run alone", "[divergence]") {
    CHECK_FALSE(equilibrium::diverged(RunOutcome{}));
    RunOutcome violation;
    violation.builder_violations = 1;
    CHECK(equilibrium::diverged(violation));
    RunOutcome inconsistent;
    inconsistent.consistent = false;
    CHECK(equilibrium::diverged(inconsistent));
}

TEST_CASE("DealerDiagnostics: estimatorsConsistent needs all four flags", "[divergence]") {
    CHECK(DealerDiagnostics{}.estimatorsConsistent());
    for (const auto flag :
         {&DealerDiagnostics::ofi_consistent, &DealerDiagnostics::volatility_consistent,
          &DealerDiagnostics::adverse_selection_consistent,
          &DealerDiagnostics::policy_consistent}) {
        DealerDiagnostics d;
        d.*flag = false;
        CHECK_FALSE(d.estimatorsConsistent());
    }
}

TEST_CASE("runSummaries: the diverging fixture passes 1000 ticks at step 219 and not before",
          "[divergence]") {
    const RunOutcome before = equilibrium::runSummaries(dt::base(dt::kSeed, dt::kSteps - 1));
    CHECK(before.max_reference_gap <= equilibrium::kMaxReferenceGapTicks);
    CHECK_FALSE(equilibrium::diverged(before));

    const RunOutcome at = equilibrium::runSummaries(dt::base());
    CHECK(at.max_reference_gap > equilibrium::kMaxReferenceGapTicks);
    CHECK(at.builder_violations == 0);  // the gap alone
    CHECK(at.consistent);
    CHECK(equilibrium::diverged(at));

    CHECK_FALSE(equilibrium::diverged(equilibrium::runSummaries(dt::base(dt::kQuietSeed))));
}

TEST_CASE("runSummaries: gap, builder violations and consistency are those of the run",
          "[divergence]") {
    // A normal run: two dealers among two fixed-spread makers.
    const RunOutcome normal = checkAgainstEngine(equilibrium::learn_test::base());
    CHECK(normal.max_reference_gap > 0.0);
    CHECK(normal.builder_violations == 0);
    CHECK(normal.consistent);
    CHECK_FALSE(equilibrium::diverged(normal));

    // Strategy 10 (behind, s = 4, f = 0) breaks the quote builder; with a second such dealer
    // the violations are summed over the seats.
    Config config = dt::base();
    auto& dealer = std::get<CompetitiveDealerConfig>(config.seats.at(dt::kDealerSeat));
    dealer = equilibrium::withStrategy(dealer, equilibrium::strategyAt(10));
    CHECK(checkAgainstEngine(config).builder_violations > 0);
    config.seats.push_back(config.seats.at(dt::kDealerSeat));
    checkAgainstEngine(config);
}
