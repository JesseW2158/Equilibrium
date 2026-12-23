#pragma once
// A small base config for the learner tests: two competitive dealers (the learning seats,
// 1 and 3) among two fixed-spread makers, so that a seat index differs from a learner index.

#include <cstddef>
#include <cstdint>
#include <vector>

#include "engine_test_agents.hpp"
#include "equilibrium/config.hpp"

namespace equilibrium::learn_test {

inline const std::vector<std::size_t> kSeats{1, 3};

inline CompetitiveDealerConfig dealer() {
    CompetitiveDealerConfig d;
    d.gamma = 0.1;
    d.beta_ticks = 1.0;
    d.sigma_prior_ticks = 1.0;
    d.a_prior_ticks = 2.0;
    return d;
}

inline Config base(std::uint64_t seed = 7, std::int64_t steps = 60) {
    Config config = engine_test::makeConfig(seed, steps);
    engine_test::addFixedMaker(config, 4);
    config.seats.emplace_back(dealer());
    engine_test::addFixedMaker(config, 6);
    config.seats.emplace_back(dealer());
    return config;
}

}  // namespace equilibrium::learn_test
