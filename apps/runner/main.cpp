#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <iterator>
#include <span>
#include <string>
#include <string_view>
#include <system_error>
#include <utility>
#include <vector>

#include "cli.hpp"
#include "dealer_export.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/engine.hpp"
#include "equilibrium/run_summary.hpp"
#include "equilibrium_io/config_json.hpp"
#include "git_info.hpp"
#include "output.hpp"

#ifndef EQUILIBRIUM_VERSION
#error "EQUILIBRIUM_VERSION must be defined by the build"
#endif

namespace {

namespace fs = std::filesystem;
using equilibrium::Config;
using equilibrium::EngineStatus;
using equilibrium::runner::LogMode;

constexpr int kExitUsage = 2;       // usage, config, directory or write error
constexpr int kExitOverflow = 3;    // some seed halted with a ledger overflow

// Reads and parses a config file; prints the errors and returns kExitUsage on failure.
int loadConfig(const std::string& path, Config& config) {
    std::ifstream in(path, std::ios::binary);
    if (!in) {
        std::cerr << "runner: cannot open config file: " << path << '\n';
        return kExitUsage;
    }
    const std::string text{std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>()};
    if (in.bad()) {
        std::cerr << "runner: error reading config file: " << path << '\n';
        return kExitUsage;
    }

    const auto parsed = equilibrium::io::parseConfig(text);
    if (!parsed.errors.empty() || !parsed.config.has_value()) {
        for (const auto& error : parsed.errors) {
            std::cerr << "config error: " << error.field << ": " << error.message << '\n';
        }
        return kExitUsage;
    }
    config = *parsed.config;
    return 0;
}

// Loads, validates and prints a config. Returns the process exit code.
int runConfig(const std::string& path) {
    Config config;
    if (const int code = loadConfig(path, config); code != 0) {
        return code;
    }
    std::cout << equilibrium::io::toJson(config) << '\n';
    return 0;
}

// Prints validate()'s problems; true if there were none.
bool validateOrReport(const Config& config) {
    const auto errors = equilibrium::validate(config);
    for (const auto& error : errors) {
        std::cerr << "config error: " << error.field << ": " << error.message << '\n';
    }
    return errors.empty();
}

bool openForWrite(std::ofstream& file, const fs::path& path) {
    file.open(path, std::ios::binary | std::ios::out | std::ios::trunc);
    if (!file) {
        std::cerr << "runner: cannot open for writing: " << path.string() << '\n';
        return false;
    }
    return true;
}

// Flushes and closes; false (with a message) if the stream went bad at any point.
bool closeChecked(std::ofstream& file, const fs::path& path) {
    file.flush();
    const bool good_before_close = file.good();
    file.close();
    if (!good_before_close || file.fail()) {
        std::cerr << "runner: error writing " << path.string() << '\n';
        return false;
    }
    return true;
}

bool writeTextFile(const fs::path& path, const std::string& text) {
    std::ofstream file;
    if (!openForWrite(file, path)) {
        return false;
    }
    file << text;
    return closeChecked(file, path);
}

struct SeedResult {
    EngineStatus status = EngineStatus::Running;
    std::int64_t steps_completed = 0;
    std::int64_t trades = 0;
    bool io_ok = true;
    std::vector<equilibrium::runner::DealerSeatReport> dealers;  // empty without dealer seats
};

// Builds the engine, runs it and fills `result` (status, steps, dealer diagnostics) and
// `stats`. A config with a competitive_dealer seat builds its seats through a collector
// (makeSeats underneath) so the diagnostics can be read while the engine is alive; any
// other config uses the engine's own constructor, unchanged.
void runEngine(const Config& config, equilibrium::StepSink* sink, SeedResult& result,
               equilibrium::EngineStats& stats) {
    equilibrium::runner::DealerSeatCollector collector(config);
    if (collector.hasDealers()) {
        equilibrium::SimulationEngine engine(config, collector.factory(), sink);
        result.status = engine.run(config.run.steps);
        result.steps_completed = engine.stepsCompleted();
        stats = engine.stats();
        result.dealers = collector.collect();  // before the engine is destroyed
    } else {
        equilibrium::SimulationEngine engine(config, sink);
        result.status = engine.run(config.run.steps);
        result.steps_completed = engine.stepsCompleted();
        stats = engine.stats();
    }
}

// Runs one seed and writes its files. `summary_file` is the batch's summary.csv (both modes).
SeedResult runSeed(const Config& config, LogMode log, const fs::path& seed_dir,
                   std::ofstream* summary_file, const fs::path& summary_path) {
    SeedResult result;
    std::error_code ec;
    fs::create_directories(seed_dir, ec);
    if (ec) {
        std::cerr << "runner: cannot create directory " << seed_dir.string() << ": "
                  << ec.message() << '\n';
        result.io_ok = false;
        return result;
    }

    // summary.csv gets a row in both log modes (ADR-009 s1): the summary and the edge
    // accumulators run beside the per-step CSV sink in full mode.
    equilibrium::EngineStats stats;
    equilibrium::SummaryAccumulator summary;
    equilibrium::runner::EdgeAccumulator edge(
        static_cast<double>(config.market.opening_price_ticks));
    if (log == LogMode::Full) {
        std::ofstream market;
        std::ofstream agents;
        std::ofstream trades;
        std::ofstream parents;
        const fs::path market_path = seed_dir / "market.csv";
        const fs::path agents_path = seed_dir / "agents.csv";
        const fs::path trades_path = seed_dir / "trades.csv";
        const fs::path parents_path = seed_dir / "parents.csv";
        if (!openForWrite(market, market_path) || !openForWrite(agents, agents_path) ||
            !openForWrite(trades, trades_path) || !openForWrite(parents, parents_path)) {
            result.io_ok = false;
            return result;
        }
        equilibrium::runner::CsvFullSink csv(market, agents, trades, parents);
        equilibrium::runner::FanOutSink sink({&csv, &summary, &edge});
        runEngine(config, &sink, result, stats);
        result.io_ok = closeChecked(market, market_path) && closeChecked(agents, agents_path) &&
                       closeChecked(trades, trades_path) && closeChecked(parents, parents_path);
    } else {
        equilibrium::runner::FanOutSink sink({&summary, &edge});
        runEngine(config, &sink, result, stats);
    }
    if (!equilibrium::runner::writeSummaryRows(*summary_file, config.run.seed, summary, edge,
                                               result.status)) {
        std::cerr << "runner: internal error: summary and edge accumulators disagree for seed "
                  << config.run.seed << '\n';
        result.io_ok = false;
    } else if (!*summary_file) {
        std::cerr << "runner: error writing " << summary_path.string() << '\n';
        result.io_ok = false;
    }
    result.trades = stats.trades;
    if (!result.io_ok) {
        return result;
    }

    equilibrium::runner::RunMetaInput meta;
    meta.config = config;
    meta.steps_completed = result.steps_completed;
    meta.status = result.status;
    meta.log = log == LogMode::Full ? "full" : "summary";
    meta.git_commit = EQUILIBRIUM_GIT_COMMIT;
    meta.version = EQUILIBRIUM_VERSION;
    meta.stats = stats;
    meta.dealers = std::move(result.dealers);
    result.io_ok = writeTextFile(seed_dir / "run_meta.json", equilibrium::runner::runMetaJson(meta));
    return result;
}

// Run mode: every seed in order, one directory per seed. Returns the exit code.
int runBatch(const equilibrium::runner::CliOptions& options) {
    Config config;
    if (const int code = loadConfig(*options.config_path, config); code != 0) {
        return code;
    }
    if (options.steps.has_value()) {
        config.run.steps = *options.steps;  // before validate(): the bounded-path rule
    }
    if (!validateOrReport(config)) {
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
    if (!openForWrite(summary_file, summary_path)) {
        return kExitUsage;
    }
    equilibrium::runner::writeSummaryHeader(summary_file);

    bool overflow = false;
    // `seed` is unsigned and `last` may be the maximum value: stop after the last
    // seed without incrementing past it.
    for (std::uint64_t seed = first;; ++seed) {
        Config seed_config = config;
        seed_config.run.seed = seed;
        if (!validateOrReport(seed_config)) {  // cheap, and does not assume seed-independence
            return kExitUsage;
        }
        const fs::path seed_dir = out_dir / ("seed_" + std::to_string(seed));
        const SeedResult result =
            runSeed(seed_config, log, seed_dir, &summary_file, summary_path);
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

    if (!closeChecked(summary_file, summary_path)) {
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
    if (parsed.options.out_dir.has_value()) {
        return runBatch(parsed.options);
    }
    if (parsed.options.config_path.has_value()) {
        return runConfig(*parsed.options.config_path);
    }
    return 0;
}
