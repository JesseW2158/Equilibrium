#pragma once
// Command-line parsing for the runner. Pure: no I/O, so it is unit-testable.
// Accepts --help/-h, --version, --config <path>, the run flags --out, --seed,
// --seeds, --steps and --log, and --mode with the flags of the 4c modes.

#include <cstddef>
#include <cstdint>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <vector>

namespace equilibrium::runner {

enum class LogMode : std::uint8_t { Full, Summary };

// --mode; absent means the plain run mode (or printing a config).
enum class RunnerMode : std::uint8_t { Learn, Pilot, Evaluate, Deviations };

// --source of --mode deviations.
enum class DeviationSource : std::uint8_t { Frozen, Joint };

// --swap <seat>:<half_spread> of --mode evaluate (ADR-012 Decision 4). Whether the seat and
// the half-spread fit the config is the mode's check.
struct SeatSwap {
    std::size_t seat = 0;
    std::int64_t half_spread_ticks = 0;
};

// The most episodes a learning run may ask for (ADR-011 s3).
inline constexpr std::int64_t kMaxEpisodes = 40'000;
inline constexpr unsigned kMaxThreads = 256;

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
    // The 4c modes (ADR-011 s8). Each takes --config and --out; the flags each one needs and
    // allows are checked here.
    std::optional<RunnerMode> mode;                            // --mode <name>
    std::optional<std::string> learn_path;                     // --learn <learn.json>
    std::optional<std::int64_t> episodes;                      // --episodes <E>
    std::optional<unsigned> threads;                           // --threads <n>; absent means 1
    std::optional<std::vector<std::size_t>> learning_seats;    // --learning-seats <i,j,..>
    std::optional<double> eta;                                 // --eta <x>
    bool plumbing = false;                                     // --plumbing
    std::optional<std::string> mixes_path;                     // --mixes <final.json>
    std::optional<std::string> episodes_path;                  // --episodes-file <episodes.jsonl>
    std::optional<DeviationSource> source;                     // --source frozen|joint
    std::optional<std::string> expect_config_hash;             // --expect-config-hash <hex>
    std::optional<std::string> expect_learn_hash;              // --expect-learn-hash <hex>
    std::optional<SeatSwap> swap;                              // --swap <seat>:<half_spread>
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
