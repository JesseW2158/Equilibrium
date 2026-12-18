#include <catch2/catch_test_macros.hpp>

#include <nlohmann/json.hpp>

#include <cstdint>
#include <set>
#include <string>
#include <vector>

#include "dealer_export.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/engine.hpp"
#include "output.hpp"

namespace er = equilibrium::runner;
using equilibrium::CompetitiveDealerConfig;
using equilibrium::Config;
using equilibrium::EngineStatus;
using equilibrium::FixedSpreadMakerConfig;
using equilibrium::SimulationEngine;

namespace {

// (push_back of a const reference: with emplace_back, GCC 13 -O3 reports a false
// -Wstringop-overflow inside std::variant's constructor.)
void addSeat(Config& config, const CompetitiveDealerConfig& seat) {
    config.seats.push_back(seat);
}

Config dealerConfig(std::uint64_t seed, std::int64_t steps, std::size_t dealer_first) {
    Config config;
    config.run.seed = seed;
    config.run.steps = steps;
    CompetitiveDealerConfig dealer;
    dealer.gamma = 0.1;
    dealer.beta_ticks = 1.0;
    if (dealer_first == 0) {
        addSeat(config, dealer);
        config.seats.emplace_back(FixedSpreadMakerConfig{});
    } else {
        config.seats.emplace_back(FixedSpreadMakerConfig{});
        addSeat(config, dealer);
        addSeat(config, dealer);
    }
    return config;
}

std::set<std::string> keysOf(const nlohmann::json& object) {
    std::set<std::string> keys;
    for (const auto& item : object.items()) {
        keys.insert(item.key());
    }
    return keys;
}

er::RunMetaInput metaFor(const Config& config, const SimulationEngine& engine,
                         std::vector<er::DealerSeatReport> dealers) {
    er::RunMetaInput input;
    input.config = config;
    input.steps_completed = engine.stepsCompleted();
    input.status = engine.status();
    input.log = "full";
    input.git_commit = "unknown";
    input.version = "0.1.0";
    input.stats = engine.stats();
    input.dealers = std::move(dealers);
    return input;
}

}  // namespace

TEST_CASE("run_meta of a config without a dealer seat has exactly the existing key set",
          "[dealer_export]") {
    Config config;
    config.run.seed = 5;
    config.run.steps = 60;
    config.seats.emplace_back(FixedSpreadMakerConfig{});
    er::DealerSeatCollector collector(config);
    CHECK_FALSE(collector.hasDealers());
    SimulationEngine engine(config);
    REQUIRE(engine.run(config.run.steps) == EngineStatus::Running);
    CHECK(collector.collect().empty());
    const auto meta =
        nlohmann::json::parse(er::runMetaJson(metaFor(config, engine, collector.collect())));
    const std::set<std::string> expected{"seed",       "steps_requested", "steps_completed",
                                         "status",     "log",             "config",
                                         "config_hash", "git_commit",     "version",
                                         "seats",      "stats"};
    CHECK(keysOf(meta) == expected);
}

TEST_CASE("the collector's factory builds the same market as makeSeats", "[dealer_export]") {
    const Config config = dealerConfig(11, 300, 0);
    SimulationEngine plain(config);
    REQUIRE(plain.run(config.run.steps) == EngineStatus::Running);

    er::DealerSeatCollector collector(config);
    REQUIRE(collector.hasDealers());
    SimulationEngine wrapped(config, collector.factory());
    REQUIRE(wrapped.run(config.run.steps) == EngineStatus::Running);
    CHECK(wrapped.stats() == plain.stats());
    CHECK(wrapped.stepsCompleted() == plain.stepsCompleted());
}

TEST_CASE("run_meta dealers: one object per dealer seat with the full key set",
          "[dealer_export]") {
    const Config config = dealerConfig(12, 800, 1);  // dealers at seat indices 1 and 2
    er::DealerSeatCollector collector(config);
    SimulationEngine engine(config, collector.factory());
    REQUIRE(engine.run(config.run.steps) == EngineStatus::Running);
    const auto reports = collector.collect();
    REQUIRE(reports.size() == 2);
    const auto meta = nlohmann::json::parse(er::runMetaJson(metaFor(config, engine, reports)));

    const std::set<std::string> top{"seed",        "steps_requested", "steps_completed",
                                    "status",      "log",             "config",
                                    "config_hash", "git_commit",      "version",
                                    "seats",       "stats",           "dealers"};
    CHECK(keysOf(meta) == top);
    const auto& dealers = meta.at("dealers");
    REQUIRE(dealers.is_array());
    REQUIRE(dealers.size() == 2);
    const std::set<std::string> dealer_keys{
        "seat_index", "agent_id", "floor_violations", "steps_acted", "steps_quoted",
        "floor_binding_share", "fallback_share", "limit_binding_share",
        "fractional_shift_share", "small_rival_share", "sigma_mean", "kappa_q05", "kappa_q50",
        "kappa_q95", "abs_shift_q05", "abs_shift_q50", "abs_shift_q95",
        "raw_markout_mean_after_burnin", "burnin_shares", "estimators_consistent",
        "builder_violations"};
    for (std::size_t i = 0; i < 2; ++i) {
        const auto& d = dealers[i];
        CHECK(keysOf(d) == dealer_keys);
        CHECK(d.at("seat_index").get<std::size_t>() == i + 1);
        CHECK(d.at("agent_id").get<std::uint32_t>() == i + 2);
        CHECK(d.at("steps_acted").get<std::int64_t>() == 800);
        CHECK(d.at("floor_violations").get<std::int64_t>() == 0);
        CHECK(d.at("estimators_consistent").get<bool>());
        CHECK(d.at("builder_violations").get<std::int64_t>() == 0);
        CHECK(d.at("kappa_q05").get<double>() <= d.at("kappa_q50").get<double>());
        CHECK(d.at("kappa_q50").get<double>() <= d.at("kappa_q95").get<double>());
        CHECK(d.at("abs_shift_q05").get<double>() <= d.at("abs_shift_q95").get<double>());
        CHECK(d.at("burnin_shares").get<double>() >= 0.0);
    }
}

TEST_CASE("run_meta dealers: the burn-in mean is null when no observation exists",
          "[dealer_export]") {
    const Config config = dealerConfig(13, 40, 0);  // far fewer steps than the burn-in
    er::DealerSeatCollector collector(config);
    SimulationEngine engine(config, collector.factory());
    REQUIRE(engine.run(config.run.steps) == EngineStatus::Running);
    const auto meta =
        nlohmann::json::parse(er::runMetaJson(metaFor(config, engine, collector.collect())));
    const auto& d = meta.at("dealers").at(0);
    CHECK(d.at("raw_markout_mean_after_burnin").is_null());
    CHECK(d.at("burnin_shares").get<double>() == 0.0);
    CHECK(d.at("seat_index").get<int>() == 0);
    CHECK(d.at("agent_id").get<int>() == 1);
}
