#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <span>
#include <string>
#include <string_view>
#include <system_error>
#include <vector>

#include "cli.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/engine.hpp"
#include "equilibrium_io/config_json.hpp"
#include "files.hpp"
#include "git_info.hpp"
#include "modes.hpp"
#include "output.hpp"
#include "run_seed.hpp"
#include "seed_manifest.hpp"

#ifndef EQUILIBRIUM_VERSION
#error "EQUILIBRIUM_VERSION must be defined by the build"
#endif
#ifndef EQUILIBRIUM_THRESHOLDS_PATH
#error "EQUILIBRIUM_THRESHOLDS_PATH must be defined by the build"
#endif

namespace {

namespace fs = std::filesystem;
using equilibrium::Config;
using equilibrium::EngineStatus;
using equilibrium::runner::kExitOverflow;
using equilibrium::runner::kExitUsage;
using equilibrium::runner::LogMode;
using equilibrium::runner::SeedResult;

// Loads, validates and prints a config. Returns the process exit code.
int runConfig(const std::string& path) {
    Config config;
    if (!equilibrium::runner::loadConfig(path, config, std::cerr)) {
        return kExitUsage;
    }
    std::cout << equilibrium::io::toJson(config) << '\n';
    return 0;
}

// The 4c modes (modes.hpp), with the source tree's seed manifest and thresholds file.
int runFourC(const equilibrium::runner::CliOptions& options) {
    const auto seeds = equilibrium::runner::loadSeedManifest(
        std::string(equilibrium::runner::defaultSeedManifestPath()));
    if (!seeds.manifest.has_value()) {
        std::cerr << "runner: " << seeds.error << '\n';
        return kExitUsage;
    }
    const equilibrium::runner::ModeContext context{*seeds.manifest, EQUILIBRIUM_THRESHOLDS_PATH,
                                                   EQUILIBRIUM_GIT_COMMIT, EQUILIBRIUM_VERSION,
                                                   std::cout,          std::cerr};
    return equilibrium::runner::runMode(options, context);
}

// Run mode: every seed in order, one directory per seed. Returns the exit code.
int runBatch(const equilibrium::runner::CliOptions& options) {
    Config config;
    if (!equilibrium::runner::loadConfig(*options.config_path, config, std::cerr)) {
        return kExitUsage;
    }
    if (options.steps.has_value()) {
        config.run.steps = *options.steps;  // before validate(): the bounded-path rule
    }
    if (!equilibrium::runner::validateOrReport(config, std::cerr)) {
        return kExitUsage;
    }

    std::uint64_t first = config.run.seed;
    std::uint64_t last = config.run.seed;
    if (options.seed.has_value()) {
        first = last = *options.seed;
    } else if (options.seeds.has_value()) {
        first = options.seeds->first;
        last = options.seeds->last;
    }
    const LogMode log = options.log.value_or(LogMode::Full);

    // The output directory: created if missing, never written into if it has content.
    const fs::path out_dir(*options.out_dir);
    std::error_code ec;
    if (fs::exists(out_dir, ec)) {
        if (!fs::is_directory(out_dir, ec)) {
            std::cerr << "runner: output path exists and is not a directory: "
                      << out_dir.string() << '\n';
            return kExitUsage;
        }
        if (fs::directory_iterator(out_dir, ec) != fs::directory_iterator()) {
            std::cerr << "runner: output directory is not empty: " << out_dir.string() << '\n';
            return kExitUsage;
        }
    }
    if (ec) {
        std::cerr << "runner: cannot inspect output directory " << out_dir.string() << ": "
                  << ec.message() << '\n';
        return kExitUsage;
    }
    fs::create_directories(out_dir, ec);
    if (ec) {
        std::cerr << "runner: cannot create output directory " << out_dir.string() << ": "
                  << ec.message() << '\n';
        return kExitUsage;
    }

    std::ofstream summary_file;
    const fs::path summary_path = out_dir / "summary.csv";
    if (!equilibrium::runner::openForWrite(summary_file, summary_path, std::cerr)) {
        return kExitUsage;
    }
    equilibrium::runner::writeSummaryHeader(summary_file);

    bool overflow = false;
    // `seed` is unsigned and `last` may be the maximum value: stop after the last
    // seed without incrementing past it.
    for (std::uint64_t seed = first;; ++seed) {
        Config seed_config = config;
        seed_config.run.seed = seed;
        // Cheap, and does not assume seed-independence.
        if (!equilibrium::runner::validateOrReport(seed_config, std::cerr)) {
            return kExitUsage;
        }
        const fs::path seed_dir = out_dir / ("seed_" + std::to_string(seed));
        const SeedResult result = equilibrium::runner::runSeed(
            seed_config, log, seed_dir, summary_file, summary_path,
            {EQUILIBRIUM_GIT_COMMIT, EQUILIBRIUM_VERSION}, std::cerr);
        if (!result.io_ok) {
            return kExitUsage;
        }
        std::cout << "seed " << seed << ": "
                  << (result.status == EngineStatus::Running ? "Running" : "LedgerOverflow")
                  << ", " << result.steps_completed << " steps, " << result.trades << " trades\n";
        overflow = overflow || result.status == EngineStatus::LedgerOverflow;
        if (seed == last) {
            break;
        }
    }

    if (!equilibrium::runner::closeChecked(summary_file, summary_path, std::cerr)) {
        return kExitUsage;
    }
    return overflow ? kExitOverflow : 0;
}

}  // namespace

int main(int argc, char** argv) {
    using namespace equilibrium::runner;

    std::vector<std::string_view> args;
    for (int i = 1; i < argc; ++i) {
        args.emplace_back(argv[i]);
    }

    const CliParseResult parsed = parseArgs(args);
    if (!parsed.error.empty()) {
        std::cerr << "runner: " << parsed.error << "\nsee runner --help\n";
        return kExitUsage;
    }
    if (parsed.options.help) {
        std::cout << usageText();
        return 0;
    }
    if (parsed.options.version) {
        std::cout << "equilibrium runner " << EQUILIBRIUM_VERSION << '\n';
        return 0;
    }
    if (parsed.options.mode.has_value()) {
        return runFourC(parsed.options);
    }
    if (parsed.options.out_dir.has_value()) {
        return runBatch(parsed.options);
    }
    if (parsed.options.config_path.has_value()) {
        return runConfig(*parsed.options.config_path);
    }
    return 0;
}
