#include "run_seed.hpp"

#include <fstream>
#include <ostream>
#include <string>
#include <system_error>
#include <utility>

#include "equilibrium/learn/run.hpp"
#include "equilibrium/run_summary.hpp"
#include "files.hpp"
#include "output.hpp"
#include "quote_log.hpp"

namespace equilibrium::runner {

namespace {

namespace fs = std::filesystem;

// Builds the engine, runs it and fills `result` (status, steps, dealer diagnostics) and
// `stats`. A config with a competitive_dealer seat builds its seats through a collector
// (makeSeats underneath) so the diagnostics can be read while the engine is alive; any
// other config uses the engine's own constructor, unchanged. With `quotes`, the dealer
// seats are wrapped in quote recorders after the collector has seen them.
void runEngine(const Config& config, StepSink* sink, SeedResult& result, EngineStats& stats,
               std::vector<QuoteRow>* quotes) {
    DealerSeatCollector collector(config);
    if (collector.hasDealers()) {
        SeatFactory factory = collector.factory();
        if (quotes != nullptr) {
            factory = withQuoteLog(std::move(factory), config, *quotes);
        }
        SimulationEngine engine(config, factory, sink);
        result.status = engine.run(config.run.steps);
        result.steps_completed = engine.stepsCompleted();
        stats = engine.stats();
        result.dealers = collector.collect();  // before the engine is destroyed
    } else {
        SimulationEngine engine(config, sink);
        result.status = engine.run(config.run.steps);
        result.steps_completed = engine.stepsCompleted();
        stats = engine.stats();
    }
}

// The core's divergence rule on the parts of a RunOutcome that decide it.
bool hasDiverged(const SummaryAccumulator& summary,
                 const std::vector<DealerSeatReport>& dealers) {
    RunOutcome outcome;
    outcome.max_reference_gap = summary.maxReferenceGap();
    outcome.consistent = summary.consistent();
    for (const DealerSeatReport& report : dealers) {
        outcome.builder_violations += report.diagnostics.builder_violations;
        outcome.consistent = outcome.consistent && report.estimators_consistent;
    }
    return diverged(outcome);
}

}  // namespace

SeedResult runSeed(const Config& config, LogMode log, const fs::path& seed_dir,
                   std::ostream& summary_file, const fs::path& summary_path, const BuildInfo& build,
                   std::ostream& err, bool quote_log) {
    SeedResult result;
    std::error_code ec;
    fs::create_directories(seed_dir, ec);
    if (ec) {
        err << "runner: cannot create directory " << seed_dir.string() << ": " << ec.message()
            << '\n';
        result.io_ok = false;
        return result;
    }

    // summary.csv gets a row in both log modes (ADR-009 s1): the summary accumulator runs
    // beside the per-step CSV sink in full mode.
    EngineStats stats;
    SummaryAccumulator summary;
    if (log == LogMode::Full) {
        std::ofstream market;
        std::ofstream agents;
        std::ofstream trades;
        std::ofstream parents;
        const fs::path market_path = seed_dir / "market.csv";
        const fs::path agents_path = seed_dir / "agents.csv";
        const fs::path trades_path = seed_dir / "trades.csv";
        const fs::path parents_path = seed_dir / "parents.csv";
        if (!openForWrite(market, market_path, err) || !openForWrite(agents, agents_path, err) ||
            !openForWrite(trades, trades_path, err) ||
            !openForWrite(parents, parents_path, err)) {
            result.io_ok = false;
            return result;
        }
        CsvFullSink csv(market, agents, trades, parents);
        FanOutSink sink({&csv, &summary});
        std::vector<QuoteRow> quotes;
        runEngine(config, &sink, result, stats, quote_log ? &quotes : nullptr);
        result.io_ok = closeChecked(market, market_path, err) &&
                       closeChecked(agents, agents_path, err) &&
                       closeChecked(trades, trades_path, err) &&
                       closeChecked(parents, parents_path, err);
        if (quote_log && result.io_ok) {
            std::ofstream file;
            const fs::path quotes_path = seed_dir / "quotes.csv";
            result.io_ok = openForWrite(file, quotes_path, err);
            if (result.io_ok) {
                writeQuotesCsv(file, std::move(quotes));
                result.io_ok = closeChecked(file, quotes_path, err);
            }
        }
    } else {
        runEngine(config, &summary, result, stats, nullptr);
    }
    if (!writeSummaryRows(summary_file, config.run.seed, summary, result.status)) {
        err << "runner: internal error: the summary accumulator is inconsistent for seed "
            << config.run.seed << '\n';
        result.io_ok = false;
    } else if (!summary_file) {
        err << "runner: error writing " << summary_path.string() << '\n';
        result.io_ok = false;
    }
    result.trades = stats.trades;
    result.diverged = hasDiverged(summary, result.dealers);  // before they move to run_meta
    if (!result.io_ok) {
        return result;
    }

    RunMetaInput meta;
    meta.config = config;
    meta.steps_completed = result.steps_completed;
    meta.status = result.status;
    meta.log = log == LogMode::Full ? "full" : "summary";
    meta.git_commit = build.git_commit;
    meta.version = build.version;
    meta.stats = stats;
    meta.dealers = std::move(result.dealers);
    result.io_ok = writeTextFile(seed_dir / "run_meta.json", runMetaJson(meta), err);
    return result;
}

}  // namespace equilibrium::runner
