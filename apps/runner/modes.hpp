#pragma once
// --mode learn, pilot, evaluate and deviations (ADR-011 s8). Every refusal happens before any
// engine run and before the output directory is created; an existing output path is never
// touched. Exit codes: 0 done; 2 refusal, usage, file, write, reproduce or worker error;
// 4 some run diverged (ADR-011 s3; learn and pilot stop there, evaluate and deviations
// finish); 3 some run halted with a ledger overflow (all files are still written). Where
// several apply, 2 comes before 4 and 4 before 3.

#include <cstdint>
#include <filesystem>
#include <functional>
#include <iosfwd>
#include <span>
#include <string>
#include <string_view>
#include <vector>

#include "cli.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/learn/learning_session.hpp"
#include "equilibrium/learn/run.hpp"
#include "seed_manifest.hpp"

namespace equilibrium::runner {

// eta(b) = 63.4, the second payoff setting deviations reports (ADR-011 s7, check 3). The
// primary setting is eta = 0 (decision U1).
inline constexpr double kEtaB = 63.4;

struct ModeContext {
    const SeedManifest& manifest;
    std::filesystem::path thresholds_path;  // .10x/sanity/phase-4c-thresholds.md
    std::string git_commit;
    std::string version;
    std::ostream& out;
    std::ostream& err;
    // The batch runner of learn, pilot and deviations; empty means runAll (parallel.hpp).
    // Tests replace it to provoke a reproduce failure, a halt or a worker exception.
    std::function<std::vector<RunOutcome>(std::span<const Config>, unsigned)> run_batch = {};
};

// Runs the mode options.mode names (it must be set). An exception becomes a message and exit
// code 2.
[[nodiscard]] int runMode(const CliOptions& options, const ModeContext& context);

// The seeds of a learning run of `episodes` episodes from `first`: "" or why they are
// refused. Outside plumbing `first` must be 60,000 and the range inside the manifest's learn
// intervals; in plumbing the range must be inside 1,950-1,999 and the plumbing intervals.
[[nodiscard]] std::string checkLearnSeeds(const SeedManifest& manifest, bool plumbing,
                                          std::uint64_t first, std::int64_t episodes);

struct LearnRun {
    Config base;
    LearnConfig learn;  // validateLearn(base, learn) is empty
    std::int64_t episodes = 0;
    bool plumbing = false;
    std::filesystem::path out_dir;  // must not exist
    unsigned threads = 1;
};

// The episode loop with its files. No seed guard: --mode learn applies checkLearnSeeds first;
// tests call this directly on small seeds.
[[nodiscard]] int learnRun(const LearnRun& run, const ModeContext& context);

}  // namespace equilibrium::runner
