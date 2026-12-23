#include "equilibrium/learn/frozen.hpp"

#include <cassert>
#include <variant>

#include "equilibrium/learn/strategy_grid.hpp"
#include "equilibrium/rng.hpp"

namespace equilibrium {

namespace {

void setStrategy(Config& config, std::size_t seat, std::size_t k) {
    auto* dealer = std::get_if<CompetitiveDealerConfig>(&config.seats[seat]);
    assert(dealer != nullptr);
    *dealer = withStrategy(*dealer, strategyAt(k));
}

}  // namespace

std::vector<std::size_t> drawProfile(std::span<const std::size_t> learning_seats,
                                     std::span<const std::vector<double>> mixes,
                                     std::uint64_t seed) {
    assert(mixes.size() == learning_seats.size());
    std::vector<std::size_t> profile;
    profile.reserve(learning_seats.size());
    for (std::size_t j = 0; j < learning_seats.size(); ++j) {
        Rng rng = Rng::forStream(seed, Stream::FrozenProfile, learning_seats[j]);
        profile.push_back(rng.categorical(mixes[j]));
    }
    return profile;
}

std::vector<Config> profileConfigs(const Config& base, std::span<const std::size_t> learning_seats,
                                   std::span<const std::size_t> profile, std::uint64_t seed) {
    assert(profile.size() == learning_seats.size());
    Config played = base;
    played.run.seed = seed;
    for (std::size_t j = 0; j < learning_seats.size(); ++j) {
        setStrategy(played, learning_seats[j], profile[j]);
    }

    std::vector<Config> configs;
    configs.reserve(1 + kNumStrategies * learning_seats.size());
    configs.push_back(played);
    for (const std::size_t seat : learning_seats) {
        for (std::size_t k = 0; k < kNumStrategies; ++k) {
            configs.push_back(played);
            setStrategy(configs.back(), seat, k);
        }
    }
    return configs;
}

}  // namespace equilibrium
