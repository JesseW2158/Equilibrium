#pragma once
// configs/seeds.json: the single definition of the seeds each mode may use (ADR-011 s7,
// Guards; ADR-006). python/src/equilibrium_analysis/seeds.py reads the same file and applies
// the same rules.

#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

namespace equilibrium::runner {

enum class SeedMode : std::uint8_t { Learn, Plumbing, Pilot, Shadow, Evaluate, Deviations };
inline constexpr std::size_t kSeedModes = 6;

struct SeedInterval {
    std::uint64_t lo = 0;
    std::uint64_t hi = 0;  // inclusive
};

struct SeedManifest {
    std::vector<SeedInterval> reserved;
    std::uint64_t test_from = 0;
    std::array<std::vector<SeedInterval>, kSeedModes> modes;  // indexed by SeedMode
    std::string text;  // the raw bytes (hashed into run_meta.json by the 4c modes)
};

struct SeedManifestResult {
    std::optional<SeedManifest> manifest;  // engaged iff error is empty
    std::string error;
};

// Strict and never throwing: an unknown or missing key, a wrong type, lo > hi or two
// overlapping intervals in one list is an error.
[[nodiscard]] SeedManifestResult parseSeedManifest(std::string_view text);
[[nodiscard]] SeedManifestResult loadSeedManifest(const std::string& path);

// configs/seeds.json of the source tree this library was built from.
[[nodiscard]] std::string_view defaultSeedManifestPath() noexcept;

// Empty if the whole range [first, first + count - 1] lies inside one interval of the mode,
// else why not. count 0 and overflow are refused. Seeds >= test_from are refused whatever the
// intervals say, and reserved seeds unless the mode is Evaluate or Deviations.
[[nodiscard]] std::string checkSeedRange(const SeedManifest& manifest, SeedMode mode,
                                         std::uint64_t first, std::uint64_t count);

}  // namespace equilibrium::runner
