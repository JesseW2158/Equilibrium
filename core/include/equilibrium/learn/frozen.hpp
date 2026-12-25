#pragma once
// Frozen-mix and deviation profiles (ADR-011 s8): the pilot, evaluate, deviations, checks
// 3-6, Phase 6, the demo, and LearningSession::episodeConfigs.

#include <cstddef>
#include <cstdint>
#include <span>
#include <vector>

#include "equilibrium/config.hpp"

namespace equilibrium {

// Each learning seat's k is drawn once per seed by
// Rng::forStream(seed, Stream::FrozenProfile, seat).categorical(mix), so one seat's draw
// does not depend on another seat's mix. Returns one k per learning seat.
// Preconditions: mixes[j] belongs to learning_seats[j], has kNumStrategies entries, all
// finite and >= 0, sum > 0.
[[nodiscard]] std::vector<std::size_t> drawProfile(std::span<const std::size_t> learning_seats,
                                                   std::span<const std::vector<double>> mixes,
                                                   std::uint64_t seed);

// The 1 + 12N configs of a profile: the played profile first, then learner-major, k-minor.
// Each is base with run.seed = seed and each learning seat's quote parameters replaced;
// entry (learner i, k) is the played profile with seat learning_seats[i] at k.
// Preconditions: profile.size() == learning_seats.size(), profile[j] < kNumStrategies, and
// each learning seat (a Config::seats index) holds a CompetitiveDealerConfig.
[[nodiscard]] std::vector<Config> profileConfigs(const Config& base,
                                                 std::span<const std::size_t> learning_seats,
                                                 std::span<const std::size_t> profile,
                                                 std::uint64_t seed);

}  // namespace equilibrium
