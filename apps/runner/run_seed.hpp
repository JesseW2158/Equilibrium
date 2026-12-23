#pragma once
// One seed of the runner with its files (plain run mode and --mode evaluate).

#include <cstdint>
#include <filesystem>
#include <iosfwd>
#include <string_view>
#include <vector>

#include "cli.hpp"
#include "dealer_export.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/engine.hpp"

namespace equilibrium::runner {

inline constexpr int kExitUsage = 2;     // usage, config, directory or write error
inline constexpr int kExitOverflow = 3;  // some seed halted with a ledger overflow
inline constexpr int kExitDiverged = 4;  // 4c modes: some run diverged (ADR-011 s3)

// What run_meta.json says about the binary.
struct BuildInfo {
    std::string_view git_commit;
    std::string_view version;
};

struct SeedResult {
    EngineStatus status = EngineStatus::Running;
    std::int64_t steps_completed = 0;
    std::int64_t trades = 0;
    bool io_ok = true;
    bool diverged = false;  // equilibrium::diverged() of this run (ADR-011 s3)
    std::vector<DealerSeatReport> dealers;  // empty without dealer seats; moved into run_meta
};

// Runs config (its seed as it stands) and writes seed_dir: run_meta.json and, in full mode,
// market.csv, agents.csv, trades.csv and parents.csv; with `quote_log` also quotes.csv
// (full mode only, ADR-011 s8). The seed's summary rows go to `summary_file`;
// `summary_path` is only named in messages.
[[nodiscard]] SeedResult runSeed(const Config& config, LogMode log,
                                 const std::filesystem::path& seed_dir,
                                 std::ostream& summary_file,
                                 const std::filesystem::path& summary_path, const BuildInfo& build,
                                 std::ostream& err, bool quote_log = false);

}  // namespace equilibrium::runner
