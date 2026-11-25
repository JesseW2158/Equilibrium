#pragma once
// Command-line parsing for the runner. Pure: no I/O, so it is unit-testable.
// Accepts --help/-h, --version, --config <path> and the run flags --out, --seed,
// --seeds, --steps and --log; later phases add the rest.

#include <cstdint>
#include <optional>
#include <span>
#include <string>
#include <string_view>

namespace equilibrium::runner {

enum class LogMode : std::uint8_t { Full, Summary };

// The seeds first..last, both included.
struct SeedRange {
    std::uint64_t first = 0;
    std::uint64_t last = 0;
};

inline constexpr std::uint64_t kMaxSeedsPerRun = 100'000;

struct CliOptions {
    bool help = false;
    bool version = false;
    std::optional<std::string> config_path;  // --config <path>
    // Run mode: selected by --out. The other run flags require it.
    std::optional<std::string> out_dir;      // --out <dir>
    std::optional<std::uint64_t> seed;       // --seed <n>; overrides run.seed
    std::optional<SeedRange> seeds;          // --seeds <a>..<b>; at most kMaxSeedsPerRun
    std::optional<std::int64_t> steps;       // --steps <n>; overwrites run.steps (range is
                                             // validate()'s job)
    std::optional<LogMode> log;              // --log full|summary; absent means full
};

struct CliParseResult {
    CliOptions options;
    std::string error;  // empty on success
};

// args excludes argv[0]. Any unknown argument, or no arguments at all, is an error.
// Every flag may appear at most once. On error the options are reset to defaults.
[[nodiscard]] CliParseResult parseArgs(std::span<const std::string_view> args);

[[nodiscard]] std::string usageText();

}  // namespace equilibrium::runner
