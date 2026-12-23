#pragma once
// A run that really diverges (ADR-011 s3): configs/phase4c/N1.json's layout (informed and
// institutional traders, one competitive dealer, no fixed-spread maker) with the dealer's
// volatility half-life at 100 steps and strategy 7 (join, s = 4, f = 1). The half-life is set
// here and not read from the file, because the committed configs use another one.

#include <catch2/catch_test_macros.hpp>

#include <cstddef>
#include <cstdint>
#include <sstream>
#include <string>
#include <variant>

#include "equilibrium/config.hpp"
#include "equilibrium/learn/strategy_grid.hpp"
#include "files.hpp"

namespace equilibrium::diverge_test {

inline constexpr std::size_t kDealerSeat = 4;
inline constexpr std::uint64_t kQuietSeed = 1'610;  // no strategy diverges within kSteps
inline constexpr std::uint64_t kSeed = 1'611;       // strategies 7 and 10 diverge
// The shortest run of kSeed that diverges with strategy 7: its gap first passes 1,000 here.
inline constexpr std::int64_t kSteps = 219;

inline Config base(std::uint64_t seed = kSeed, std::int64_t steps = kSteps) {
    Config config;
    std::ostringstream err;
    REQUIRE(runner::loadConfig(std::string(EQUILIBRIUM_REPO_CONFIGS_DIR) + "/phase4c/N1.json",
                               config, err));
    auto& dealer = std::get<CompetitiveDealerConfig>(config.seats.at(kDealerSeat));
    dealer.sigma_half_life_steps = 100.0;
    dealer = withStrategy(dealer, strategyAt(7));
    config.run.seed = seed;
    config.run.steps = steps;
    return config;
}

}  // namespace equilibrium::diverge_test
