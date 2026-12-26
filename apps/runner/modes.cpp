#include "modes.hpp"

#include <nlohmann/json.hpp>

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstddef>
#include <fstream>
#include <limits>
#include <optional>
#include <ostream>
#include <sstream>
#include <stdexcept>
#include <system_error>
#include <utility>
#include <variant>

#include "equilibrium/learn/frozen.hpp"
#include "equilibrium/learn/strategy_grid.hpp"
#include "equilibrium/rng.hpp"
#include "equilibrium_io/learn_json.hpp"
#include "files.hpp"
#include "mode_files.hpp"
#include "mode_json.hpp"
#include "output.hpp"
#include "parallel.hpp"
#include "run_seed.hpp"

namespace equilibrium::runner {

namespace {

namespace fs = std::filesystem;
using Json = nlohmann::ordered_json;

constexpr std::uint64_t kFirstLearningSeed = 60'000;
// The plumbing seeds a learning run may use (ADR-011 s3): the other plumbing interval of
// the manifest is for evaluation.
constexpr std::uint64_t kPlumbingLearnFirst = 1'950;
constexpr std::uint64_t kPlumbingLearnLast = 1'999;

// A refusal or a failure: runMode prints the message and exits with kExitUsage.
[[noreturn]] void fail(const std::string& message) { throw std::runtime_error(message); }

// --- shared by the modes ------------------------------------------------------------------

Config loadBase(const CliOptions& options, const ModeContext& context) {
    Config config;
    if (!loadConfig(*options.config_path, config, context.err) ||
        !validateOrReport(config, context.err)) {
        fail("cannot use the config file " + *options.config_path);
    }
    return config;
}

void expectHash(const std::optional<std::string>& expected, const std::string& actual,
                const std::string& what) {
    if (expected && *expected != actual) {
        fail("the " + what + " is " + actual + ", not the expected " + *expected);
    }
}

// validateLearn() for the learning seats (and eta) that come from the command line or an
// input file.
void checkSeats(const Config& base, const std::vector<std::size_t>& seats, double eta,
                const ModeContext& context) {
    LearnConfig learn;
    learn.learning_seats = seats;
    learn.eta = eta;
    learn.scale = 1.0;  // not used
    const auto errors = validateLearn(base, learn);
    for (const auto& error : errors) {
        context.err << "config error: " << error.field << ": " << error.message << '\n';
    }
    if (!errors.empty()) {
        fail("unusable learning_seats or eta");
    }
}

// The number of seeds of --seeds, all inside one interval of `mode`.
std::uint64_t checkSeeds(const CliOptions& options, SeedMode mode, const ModeContext& context) {
    const std::uint64_t first = options.seeds->first;
    const std::uint64_t count = options.seeds->last - first + 1;
    if (const std::string problem = checkSeedRange(context.manifest, mode, first, count);
        !problem.empty()) {
        fail(problem);
    }
    return count;
}

// An existing output path is never touched: checked before the other work, created last.
void requireNewOutput(const fs::path& out) {
    std::error_code ec;
    const bool exists = fs::exists(out, ec);
    if (ec) {
        fail("cannot inspect the output directory " + out.string() + ": " + ec.message());
    }
    if (exists) {
        fail("output path already exists: " + out.string());
    }
}

void createOutput(const fs::path& out) {
    std::error_code ec;
    fs::create_directories(out, ec);
    if (ec) {
        fail("cannot create the output directory " + out.string() + ": " + ec.message());
    }
}

void writeOut(const fs::path& path, const std::string& text, const ModeContext& context) {
    if (!writeTextFile(path, text, context.err)) {
        fail("cannot write " + path.string());
    }
}

std::vector<RunOutcome> runBatchOf(const ModeContext& context, std::span<const Config> configs,
                                   unsigned threads) {
    return context.run_batch ? context.run_batch(configs, threads) : runAll(configs, threads);
}

// The entries (learner i, played_i) that do not reproduce the played run, entry [0]
// (ADR-011 s3).
std::int64_t countReproduceFailures(std::span<const RunOutcome> runs,
                                    std::span<const std::size_t> profile) {
    std::int64_t failures = 0;
    for (std::size_t i = 0; i < profile.size(); ++i) {
        failures += runs[1 + kNumStrategies * i + profile[i]] == runs[0] ? 0 : 1;
    }
    return failures;
}

// The one precedence of the exit codes of a mode that ran: a reproduce failure, then a
// diverged run, then a halt. (Refusals and write errors leave through fail(), with 2.)
int modeExit(bool reproduce_failed, bool any_diverged, bool any_halted) {
    if (reproduce_failed) {
        return kExitUsage;
    }
    if (any_diverged) {
        return kExitDiverged;
    }
    return any_halted ? kExitOverflow : 0;
}

// Why a learn or pilot run stops: the first diverged run of the batch. Never a payoff.
std::string divergedMessage(std::span<const RunOutcome> runs) {
    const auto run = std::find_if(runs.begin(), runs.end(),
                                  [](const RunOutcome& r) { return diverged(r); });
    std::ostringstream text;
    text << "run " << run - runs.begin() << " of the batch diverged: gap "
         << run->max_reference_gap << " ticks, builder violations " << run->builder_violations
         << (run->consistent ? "" : ", inconsistent estimator or accumulator");
    return text.str();
}

// Integrity counts over every run of a mode.
struct Counts {
    std::int64_t halted = 0;  // episodes or seeds with a halted run
    std::int64_t reproduce_failures = 0;
    std::int64_t conservation_failures = 0;  // episodes or seeds where CONS-T failed
    std::int64_t diverged_runs = 0;
    EngineStats integrity;

    void add(const EpisodeResult& result, std::int64_t failures) {
        halted += result.halted ? 1 : 0;
        reproduce_failures += failures;
        conservation_failures += result.conserved ? 0 : 1;
        diverged_runs += result.diverged_runs;
        integrity.maker_marketable += result.integrity.maker_marketable;
        integrity.rejected_orders += result.integrity.rejected_orders;
        integrity.rejected_cancels += result.integrity.rejected_cancels;
    }

    [[nodiscard]] Json json() const {
        Json j = Json::object();
        j["halted"] = halted;
        j["reproduce_failures"] = reproduce_failures;
        j["diverged_runs"] = diverged_runs;
        const Json failures = integrityJson(integrity);
        for (const auto& item : failures.items()) {
            j[item.key()] = item.value();
        }
        j["conservation_failures"] = conservation_failures;
        return j;
    }

    [[nodiscard]] int exitCode() const {
        return modeExit(reproduce_failures > 0, diverged_runs > 0, halted > 0);
    }
};

void warnIntegrity(const Counts& counts, const ModeContext& context) {
    if (counts.integrity.maker_marketable != 0 || counts.integrity.rejected_orders != 0 ||
        counts.integrity.rejected_cancels != 0 || counts.conservation_failures != 0) {
        context.err << "runner: integrity counts are not zero; find the bug before any result "
                       "is read\n";
    }
}

// What the run_meta.json of every 4c mode starts with.
Json baseMeta(const ModeContext& context, const char* mode, const Config& base) {
    Json meta = Json::object();
    meta["mode"] = mode;
    meta["git_commit"] = context.git_commit;
    meta["version"] = context.version;
    meta["config_hash"] = configHash(base);
    meta["seed_manifest_hash"] = hex16(fnv1a64(context.manifest.text));
    return meta;
}

Json seedsJson(std::uint64_t first, std::uint64_t last) {
    Json j = Json::object();
    j["first"] = first;
    j["last"] = last;
    return j;
}

// --- learn --------------------------------------------------------------------------------

int learnMode(const CliOptions& options, const ModeContext& context) {
    const Config base = loadBase(options, context);
    std::string text;
    if (!readTextFile(*options.learn_path, text)) {
        fail("cannot read the learn file " + *options.learn_path);
    }
    const auto parsed = io::parseLearnConfig(text, base);
    if (!parsed.config) {
        for (const auto& error : parsed.errors) {
            context.err << "learn config error: " << error.field << ": " << error.message << '\n';
        }
        fail("cannot use the learn file " + *options.learn_path);
    }
    const LearnConfig& learn = *parsed.config;
    expectHash(options.expect_config_hash, configHash(base), "config hash");
    expectHash(options.expect_learn_hash, hex16(fnv1a64(io::toJson(learn))), "learn hash");
    if (const std::string problem = checkLearnSeeds(context.manifest, options.plumbing,
                                                    learn.first_episode_seed, *options.episodes);
        !problem.empty()) {
        fail(problem);
    }
    return learnRun(LearnRun{base, learn, *options.episodes, options.plumbing, *options.out_dir,
                             options.threads.value_or(1)},
                    context);
}

// --- pilot --------------------------------------------------------------------------------

// The ordinary (n - 1) sample standard deviation of a[s] - b[s], by Welford's recurrence (a
// constant difference gives exactly 0). The mean stays in here: the pilot writes no mean.
double sdOfDifference(const std::vector<double>& a, const std::vector<double>& b) {
    double mean = 0.0;
    double sum = 0.0;
    for (std::size_t s = 0; s < a.size(); ++s) {
        const double d = a[s] - b[s];
        const double delta = d - mean;
        mean += delta / static_cast<double>(s + 1);
        sum += delta * (d - mean);
    }
    return a.size() < 2 ? 0.0 : std::sqrt(sum / static_cast<double>(a.size() - 1));
}

// u[learner][k][seed] of one estimator.
using Payoffs = std::vector<std::vector<std::vector<double>>>;

Json extremaJson(const std::vector<std::vector<double>>& per_k) {
    double max_u = -std::numeric_limits<double>::infinity();
    double min_u = std::numeric_limits<double>::infinity();
    for (const auto& values : per_k) {
        for (const double u : values) {
            max_u = std::max(max_u, u);
            min_u = std::min(min_u, u);
        }
    }
    Json j = Json::object();
    const bool none = max_u < min_u;  // every seed halted: the aggregator refuses the file
    j["max_u"] = none ? 0.0 : max_u;
    j["min_u"] = none ? 0.0 : min_u;
    return j;
}

int pilotMode(const CliOptions& options, const ModeContext& context) {
    if (options.plumbing) {
        fail("--mode pilot does not take --plumbing");
    }
    const Config base = loadBase(options, context);
    const std::vector<std::size_t>& seats = *options.learning_seats;
    checkSeats(base, seats, *options.eta, context);
    expectHash(options.expect_config_hash, configHash(base), "config hash");
    const std::uint64_t count = checkSeeds(options, SeedMode::Pilot, context);
    if (count < 2) {
        fail("the pilot needs at least two seeds for a standard deviation");
    }
    const fs::path out(*options.out_dir);
    requireNewOutput(out);
    createOutput(out);

    // The session only builds the configs and assembles the payoffs: u is the edge, u_other
    // pnl_fund. No learner samples or updates.
    LearnConfig learn;
    learn.learning_seats = seats;
    learn.estimator = PayoffEstimator::Edge;
    learn.eta = *options.eta;
    learn.scale = 1.0;
    const LearningSession session(base, learn);
    const std::vector<std::vector<double>> uniform(
        seats.size(),
        std::vector<double>(kNumStrategies, 1.0 / static_cast<double>(kNumStrategies)));
    Payoffs edge(seats.size(), std::vector<std::vector<double>>(kNumStrategies));
    Payoffs pnl_fund = edge;
    Counts counts;
    std::vector<std::uint64_t> seeds;
    for (std::uint64_t s = 0; s < count; ++s) {
        const std::uint64_t seed = options.seeds->first + s;
        seeds.push_back(seed);
        const std::vector<std::size_t> profile = drawProfile(seats, uniform, seed);
        const std::vector<RunOutcome> runs = runBatchOf(
            context, session.episodeConfigs(profile, seed), options.threads.value_or(1));
        const EpisodeResult result = session.assemble(seed, profile, runs);
        counts.add(result, countReproduceFailures(runs, profile));
        if (result.diverged_runs != 0) {
            // The pilot stops here and writes no pilot.json (ADR-011 s3).
            context.err << "runner: seed " << seed << ": " << divergedMessage(runs) << '\n';
            break;
        }
        if (result.halted) {
            continue;
        }
        for (std::size_t i = 0; i < seats.size(); ++i) {
            for (std::size_t k = 0; k < kNumStrategies; ++k) {
                edge[i][k].push_back(result.u[i][k]);
                pnl_fund[i][k].push_back(result.u_other[i][k]);
            }
        }
    }

    const bool complete = counts.diverged_runs == 0;
    if (complete) {
        Json learners = Json::array();
        for (std::size_t i = 0; i < seats.size(); ++i) {
            Json pairs = Json::array();
            for (std::size_t k = 0; k < kNumStrategies; ++k) {
                for (std::size_t kp = k + 1; kp < kNumStrategies; ++kp) {
                    Json pair = Json::object();
                    pair["k"] = k;
                    pair["kp"] = kp;
                    pair["sd_edge"] = sdOfDifference(edge[i][k], edge[i][kp]);
                    pair["sd_pnl_fund"] = sdOfDifference(pnl_fund[i][k], pnl_fund[i][kp]);
                    pairs.push_back(std::move(pair));
                }
            }
            Json learner = Json::object();
            learner["seat"] = seats[i];
            learner["pairs"] = std::move(pairs);
            learner["edge"] = extremaJson(edge[i]);
            learner["pnl_fund"] = extremaJson(pnl_fund[i]);
            learners.push_back(std::move(learner));
        }
        // The format of python/src/equilibrium_analysis/pilot_select.py, exactly.
        Json provenance = Json::object();
        provenance["git_commit"] = context.git_commit;
        provenance["config_hash"] = configHash(base);
        provenance["learning_seats"] = seats;
        provenance["eta"] = *options.eta;
        provenance["steps"] = base.run.steps;
        provenance["seeds"] = seeds;
        Json pilot = Json::object();
        pilot["format"] = "equilibrium-pilot-1";
        pilot["provenance"] = std::move(provenance);
        pilot["counts"] = counts.json();
        pilot["learners"] = std::move(learners);
        writeOut(out / "pilot.json", pilot.dump(2) + "\n", context);
    }

    Json meta = baseMeta(context, "pilot", base);
    meta["seeds"] = seedsJson(options.seeds->first, options.seeds->last);
    if (!complete) {
        meta["counts"] = counts.json();  // there is no pilot.json to hold them
    }
    meta["complete"] = complete;
    writeOut(out / "run_meta.json", meta.dump(2) + "\n", context);

    warnIntegrity(counts, context);
    context.out << "pilot: " << seeds.size() << " seeds, " << counts.halted << " halted, "
                << counts.reproduce_failures << " reproduce failures, " << counts.diverged_runs
                << " diverged runs\n";
    return counts.exitCode();
}

// --- evaluate and deviations --------------------------------------------------------------

// What evaluate and deviations take from their input file, after every check.
struct Frozen {
    Config base;
    Provenance provenance;
    std::vector<std::vector<double>> mixes;  // mixes file
    EpisodesFile episodes;                   // episodes file
    std::string input_hash;
    std::optional<std::string> thresholds_hash;
    std::uint64_t seeds = 0;
};

Frozen loadFrozen(const CliOptions& options, const ModeContext& context, SeedMode mode) {
    Frozen frozen;
    frozen.base = loadBase(options, context);
    expectHash(options.expect_config_hash, configHash(frozen.base), "config hash");
    if (!options.plumbing && !options.expect_learn_hash) {
        fail("--expect-learn-hash is required outside --plumbing");
    }

    const bool joint = options.source == DeviationSource::Joint;
    const std::string& path = joint ? *options.episodes_path : *options.mixes_path;
    std::string text;
    if (!readTextFile(path, text)) {
        fail(std::string("cannot read the ") + (joint ? "episodes" : "mixes") + " file " + path);
    }
    frozen.input_hash = hex16(fnv1a64(text));
    if (joint) {
        if (const std::string error = parseEpisodesFile(text, frozen.episodes); !error.empty()) {
            fail(error);
        }
        frozen.provenance = frozen.episodes.provenance;
        if (frozen.episodes.profiles.empty()) {
            fail("the episodes file has no episode that was not voided");
        }
    } else {
        MixesFile file;
        if (const std::string error = parseMixesFile(text, file); !error.empty()) {
            fail(error);
        }
        frozen.provenance = std::move(file.provenance);
        frozen.mixes = std::move(file.mixes);
    }

    if (frozen.provenance.config_hash != configHash(frozen.base)) {
        fail("the input was written for config hash " + frozen.provenance.config_hash +
             ", but --config has " + configHash(frozen.base));
    }
    if (frozen.provenance.synthetic != options.plumbing) {
        fail(options.plumbing ? "--plumbing reads only inputs marked synthetic"
                              : "the input is marked synthetic: only --plumbing reads it");
    }
    expectHash(options.expect_learn_hash, frozen.provenance.learn_hash,
               "learn hash of the input");
    checkSeats(frozen.base, frozen.provenance.learning_seats, 0.0, context);
    frozen.seeds = checkSeeds(options, options.plumbing ? SeedMode::Plumbing : mode, context);

    std::string thresholds;
    if (readTextFile(context.thresholds_path, thresholds)) {
        frozen.thresholds_hash = hex16(fnv1a64(thresholds));
    } else if (!options.plumbing) {
        fail("the thresholds file is missing: " + context.thresholds_path.string());
    }
    requireNewOutput(*options.out_dir);
    return frozen;
}

// The run_meta.json of evaluate and deviations, before what is particular to each.
Json frozenMeta(const ModeContext& context, const char* mode, const CliOptions& options,
                const Frozen& frozen) {
    Json meta = baseMeta(context, mode, frozen.base);
    meta["plumbing"] = options.plumbing;
    meta["thresholds_hash"] =
        frozen.thresholds_hash ? Json(*frozen.thresholds_hash) : Json(nullptr);
    meta["input_hash"] = frozen.input_hash;
    meta["learn_hash"] = frozen.provenance.learn_hash;
    meta["learning_seats"] = frozen.provenance.learning_seats;
    meta["seeds"] = seedsJson(options.seeds->first, options.seeds->last);
    return meta;
}

// The maker that --swap puts on a learning seat, at the quote size of the dealer it replaces
// (ADR-012 Decision 4); none without the flag.
std::optional<FixedSpreadMakerConfig> swapMaker(const CliOptions& options, const Frozen& frozen,
                                                const ModeContext& context) {
    if (!options.swap) {
        return std::nullopt;
    }
    const std::size_t seat = options.swap->seat;
    const std::vector<std::size_t>& seats = frozen.provenance.learning_seats;
    if (std::find(seats.begin(), seats.end(), seat) == seats.end()) {
        fail("--swap: seat " + std::to_string(seat) + " is not a learning seat of the input");
    }
    const FixedSpreadMakerConfig maker{
        options.swap->half_spread_ticks,
        std::get<CompetitiveDealerConfig>(frozen.base.seats[seat]).quote_qty};
    Config swapped = frozen.base;  // only to have validate() judge the maker
    swapped.seats[seat] = maker;
    if (!validateOrReport(swapped, context.err)) {
        fail("--swap: cannot use a fixed_spread_maker with that half-spread");
    }
    return maker;
}

int evaluateMode(const CliOptions& options, const ModeContext& context) {
    const Frozen frozen = loadFrozen(options, context, SeedMode::Evaluate);
    const std::optional<FixedSpreadMakerConfig> swap = swapMaker(options, frozen, context);
    const fs::path out(*options.out_dir);
    createOutput(out);
    const LogMode log = options.log.value_or(LogMode::Full);
    const BuildInfo build{context.git_commit, context.version};
    const fs::path summary_path = out / "summary.csv";
    const std::vector<std::size_t>& seats = frozen.provenance.learning_seats;

    struct PerSeed {
        SeedResult result;
        std::ostringstream summary;
        std::ostringstream err;
    };
    std::vector<PerSeed> per_seed(frozen.seeds);
    parallelFor(per_seed.size(), options.threads.value_or(1), [&](std::size_t s) {
        const std::uint64_t seed = options.seeds->first + s;
        const std::vector<std::size_t> profile = drawProfile(seats, frozen.mixes, seed);
        Config config = profileConfigs(frozen.base, seats, profile, seed).front();
        if (swap) {
            config.seats[options.swap->seat] = *swap;
        }
        PerSeed& slot = per_seed[s];
        slot.result = runSeed(config, log, out / ("seed_" + std::to_string(seed)), slot.summary,
                              summary_path, build, slot.err, log == LogMode::Full);
    });

    std::ostringstream summary;
    writeSummaryHeader(summary);
    bool overflow = false;
    std::vector<std::uint64_t> diverged_seeds;
    for (std::size_t s = 0; s < per_seed.size(); ++s) {
        const PerSeed& slot = per_seed[s];
        context.err << slot.err.str();
        if (!slot.result.io_ok) {
            fail("a seed's files could not be written");
        }
        summary << slot.summary.str();
        overflow = overflow || slot.result.status == EngineStatus::LedgerOverflow;
        if (slot.result.diverged) {
            diverged_seeds.push_back(options.seeds->first + s);
        }
        context.out << "seed " << options.seeds->first + s << ": "
                    << (slot.result.status == EngineStatus::Running ? "Running"
                                                                    : "LedgerOverflow")
                    << ", " << slot.result.steps_completed << " steps, " << slot.result.trades
                    << " trades\n";
    }
    writeOut(summary_path, summary.str(), context);

    Json meta = frozenMeta(context, "evaluate", options, frozen);
    meta["log"] = log == LogMode::Full ? "full" : "summary";
    meta["diverged_runs"] = diverged_seeds.size();  // one run per seed
    // A test run shows its headline without the diverged seeds too, and summary logs do not
    // say which they are (headline plan, "Void"). Other runs' files are as before.
    if (!diverged_seeds.empty() && options.seeds->last >= context.manifest.test_from) {
        meta["diverged_seeds"] = diverged_seeds;
    }
    if (swap) {
        Json seat = Json::object();
        seat["seat"] = options.swap->seat;
        seat["half_spread_ticks"] = swap->half_spread_ticks;
        seat["quote_qty"] = swap->quote_qty;
        meta["swap"] = std::move(seat);
    }
    writeOut(out / "run_meta.json", meta.dump(2) + "\n", context);
    return modeExit(false, !diverged_seeds.empty(), overflow);
}

int deviationsMode(const CliOptions& options, const ModeContext& context) {
    const Frozen frozen = loadFrozen(options, context, SeedMode::Deviations);
    const fs::path out(*options.out_dir);
    createOutput(out);
    const std::vector<std::size_t>& seats = frozen.provenance.learning_seats;
    const bool joint = options.source == DeviationSource::Joint;

    // The sessions only build the configs and assemble the payoffs: u is the edge, u_other
    // pnl_fund, at eta = 0 (decision U1) and at eta(b).
    LearnConfig learn;
    learn.learning_seats = seats;
    learn.estimator = PayoffEstimator::Edge;
    learn.scale = 1.0;
    const LearningSession at_zero(frozen.base, learn);
    learn.eta = kEtaB;
    const LearningSession at_b(frozen.base, learn);

    std::ofstream file;
    const fs::path path = out / "deviations.jsonl";
    if (!openForWrite(file, path, context.err)) {
        fail("cannot write " + path.string());
    }
    Counts counts;
    for (std::uint64_t s = 0; s < frozen.seeds; ++s) {
        const std::uint64_t seed = options.seeds->first + s;
        std::vector<std::size_t> profile;
        Json source_episode = nullptr;
        if (joint) {
            Rng rng = Rng::forStream(seed, Stream::JointSample, 0);
            const auto drawn = static_cast<std::size_t>(
                rng.uniformInt(frozen.episodes.profiles.size()));
            profile = frozen.episodes.profiles[drawn];
            source_episode = frozen.episodes.episodes[drawn];
        } else {
            profile = drawProfile(seats, frozen.mixes, seed);
        }
        const std::vector<RunOutcome> runs = runBatchOf(
            context, at_zero.episodeConfigs(profile, seed), options.threads.value_or(1));
        const EpisodeResult result = at_zero.assemble(seed, profile, runs);
        const EpisodeResult result_b = at_b.assemble(seed, profile, runs);
        const std::int64_t failures = countReproduceFailures(runs, profile);
        counts.add(result, failures);

        Json line = Json::object();
        line["seed"] = seed;
        line["profile"] = profile;
        line["source_episode"] = std::move(source_episode);
        line["seats"] = seats;
        line["halted"] = result.halted;
        line["played_reproduced"] = failures == 0;
        line["conserved"] = result.conserved;
        line["diverged_runs"] = result.diverged_runs;
        line["integrity"] = integrityJson(result.integrity);
        Json learners = nullptr;  // a halted seed has no payoff
        if (!result.halted) {
            learners = Json::array();
            for (std::size_t i = 0; i < seats.size(); ++i) {
                Json learner = Json::object();
                learner["seat"] = seats[i];
                learner["edge"] = result.u[i];
                learner["pnl_fund"] = result.u_other[i];
                learner["edge_eta_b"] = result_b.u[i];
                learner["pnl_fund_eta_b"] = result_b.u_other[i];
                learners.push_back(std::move(learner));
            }
        }
        line["learners"] = std::move(learners);
        file << line.dump() << '\n' << std::flush;
    }
    if (!closeChecked(file, path, context.err)) {
        fail("cannot write " + path.string());
    }

    Json meta = frozenMeta(context, "deviations", options, frozen);
    meta["source"] = joint ? "joint" : "frozen";
    meta["eta"] = 0.0;
    meta["eta_b"] = kEtaB;
    meta["counts"] = counts.json();
    writeOut(out / "run_meta.json", meta.dump(2) + "\n", context);

    warnIntegrity(counts, context);
    context.out << "deviations: " << frozen.seeds << " seeds, " << counts.halted << " halted, "
                << counts.reproduce_failures << " reproduce failures, " << counts.diverged_runs
                << " diverged runs\n";
    return counts.exitCode();
}

}  // namespace

std::string checkLearnSeeds(const SeedManifest& manifest, bool plumbing, std::uint64_t first,
                            std::int64_t episodes) {
    if (episodes < 1) {
        return "a learning run needs at least one episode";
    }
    const auto count = static_cast<std::uint64_t>(episodes);
    if (!plumbing && first != kFirstLearningSeed) {
        return "a learning run outside --plumbing needs first_episode_seed = 60000, not " +
               std::to_string(first);
    }
    if (plumbing && (first < kPlumbingLearnFirst || first > kPlumbingLearnLast ||
                     count > kPlumbingLearnLast - first + 1)) {
        return "a --plumbing learning run uses seeds 1950..1999 only";
    }
    return checkSeedRange(manifest, plumbing ? SeedMode::Plumbing : SeedMode::Learn, first, count);
}

int learnRun(const LearnRun& run, const ModeContext& context) {
    const fs::path& out = run.out_dir;
    requireNewOutput(out);
    createOutput(out);

    const std::string learn_text = io::toJson(run.learn);
    Provenance provenance;
    provenance.learning_seats = run.learn.learning_seats;
    provenance.config_hash = configHash(run.base);
    provenance.learn_hash = hex16(fnv1a64(learn_text));
    provenance.learning_seed = run.learn.learning_seed;
    provenance.scale = run.learn.scale;
    provenance.estimator = Json::parse(learn_text).at("estimator").get<std::string>();
    provenance.episodes_requested = run.episodes;
    provenance.git_commit = context.git_commit;

    // A plumbing run writes no payoff, mix or regret, so it has no episodes file.
    std::ofstream episodes;
    const fs::path episodes_path = out / "episodes.jsonl";
    if (!run.plumbing) {
        if (!openForWrite(episodes, episodes_path, context.err)) {
            fail("cannot write " + episodes_path.string());
        }
        episodes << episodesHeaderLine(provenance) << std::flush;
    }

    LearningSession session(run.base, run.learn);
    const std::size_t n = run.learn.learning_seats.size();
    Counts counts;
    std::int64_t episodes_run = 0;
    std::int64_t engine_runs = 0;
    double max_abs_u = 0.0;
    std::vector<std::uint64_t> seeds;
    std::vector<std::vector<std::size_t>> profiles;
    const auto start = std::chrono::steady_clock::now();
    for (std::int64_t e = 0; e < run.episodes; ++e) {
        const std::uint64_t seed = session.episodeSeed(e);
        const std::vector<std::size_t> profile = session.sampleProfile();
        EpisodeRecord record;
        for (std::size_t i = 0; i < n; ++i) {
            record.mixes.push_back(session.learner(i).mix());
        }
        const std::vector<RunOutcome> runs =
            runBatchOf(context, session.episodeConfigs(profile, seed), run.threads);
        engine_runs += static_cast<std::int64_t>(runs.size());
        EpisodeResult result = session.assemble(seed, profile, runs);
        const std::int64_t failures = countReproduceFailures(runs, profile);
        counts.add(result, failures);
        const ClipCounts before = session.clips();
        session.apply(result);  // updates nothing if diverged, halted or not reproduced
        if (failures != 0) {
            // A determinism defect: stop here, and leave the episode out so that neither
            // file reads as complete (ADR-011 s3).
            context.err << "runner: episode " << e << " (seed " << seed
                        << "): the played profile did not reproduce\n";
            break;
        }
        if (result.diverged_runs != 0) {
            // The same stop: the episode is left out (ADR-011 s3).
            context.err << "runner: episode " << e << " (seed " << seed
                        << "): " << divergedMessage(runs) << '\n';
            break;
        }
        ++episodes_run;
        seeds.push_back(seed);
        profiles.push_back(profile);
        if (run.plumbing) {
            continue;
        }
        if (!result.halted) {
            for (const auto& per_k : result.u) {
                for (const double u : per_k) {
                    max_abs_u = std::max(max_abs_u, std::abs(u));
                }
            }
        }
        record.episode = e;
        record.seed = seed;
        record.profile = profile;
        record.u = std::move(result.u);
        record.u_other = std::move(result.u_other);
        record.clips.evaluations = session.clips().evaluations - before.evaluations;
        record.clips.clipped_high = session.clips().clipped_high - before.clipped_high;
        record.clips.clipped_low = session.clips().clipped_low - before.clipped_low;
        record.integrity = result.integrity;
        record.conserved = result.conserved;
        record.voided = result.halted;
        episodes << episodeLine(record) << std::flush;
        if (!episodes) {
            fail("error writing " + episodes_path.string());
        }
    }
    const std::chrono::duration<double> wall = std::chrono::steady_clock::now() - start;
    const bool complete = counts.reproduce_failures == 0 && counts.diverged_runs == 0 &&
                          episodes_run == run.episodes;

    if (run.plumbing) {
        Json plumbing = Json::object();
        plumbing["learning_seats"] = provenance.learning_seats;
        plumbing["config_hash"] = provenance.config_hash;
        plumbing["learn_hash"] = provenance.learn_hash;
        plumbing["episodes_requested"] = provenance.episodes_requested;
        plumbing["git_commit"] = provenance.git_commit;
        plumbing["complete"] = complete;
        plumbing["wall_time_seconds"] = wall.count();
        plumbing["engine_runs"] = engine_runs;
        plumbing["episodes_run"] = episodes_run;
        plumbing["voided_episodes"] = session.voidedEpisodes();
        plumbing["reproduce_failures"] = counts.reproduce_failures;
        plumbing["diverged_runs"] = counts.diverged_runs;
        plumbing["integrity"] = integrityJson(counts.integrity);
        plumbing["conserved"] = counts.conservation_failures == 0;
        plumbing["seeds"] = seeds;
        plumbing["profiles"] = profiles;
        writeOut(out / "plumbing.json", plumbing.dump(2) + "\n", context);
    } else {
        if (!closeChecked(episodes, episodes_path, context.err)) {
            fail("error writing " + episodes_path.string());
        }
        // clip.json before final.json: the S rerun decision and the integrity clearance are
        // made from it without opening a mix, a payoff or a regret (ADR-011 s5, s8).
        const ClipCounts& clips = session.clips();
        Json clip = Json::object();
        clip["scale"] = run.learn.scale;
        clip["evaluations"] = clips.evaluations;
        clip["clipped_high"] = clips.clipped_high;
        clip["clipped_low"] = clips.clipped_low;
        clip["clip_rate"] =
            clips.evaluations == 0
                ? 0.0
                : static_cast<double>(clips.clipped_high + clips.clipped_low) /
                      static_cast<double>(clips.evaluations);
        clip["max_abs_u"] = max_abs_u;
        clip["episodes_requested"] = run.episodes;
        clip["episodes_run"] = episodes_run;
        clip["voided_episodes"] = session.voidedEpisodes();
        clip["reproduce_failures"] = counts.reproduce_failures;
        clip["diverged_runs"] = counts.diverged_runs;
        clip["integrity"] = integrityJson(counts.integrity);
        clip["conserved"] = counts.conservation_failures == 0;
        writeOut(out / "clip.json", clip.dump(2) + "\n", context);

        FinalState state;
        state.complete = complete;
        state.episodes_run = episodes_run;
        for (std::size_t i = 0; i < n; ++i) {
            const RegretLearner& learner = session.learner(i);
            state.average_mixes.push_back(learner.averageMix());
            state.played_frequencies.push_back(learner.playedFrequencies());
            const auto regret = learner.cumulativeRegret();
            state.cumulative_regrets.emplace_back(regret.begin(), regret.end());
        }
        state.clips = clips;
        state.voided_episodes = session.voidedEpisodes();
        state.reproduce_failures = counts.reproduce_failures;
        writeOut(out / "final.json", finalJson(provenance, state), context);
    }

    Json meta = baseMeta(context, "learn", run.base);
    meta["plumbing"] = run.plumbing;
    meta["learn_hash"] = provenance.learn_hash;
    meta["learning_seed"] = run.learn.learning_seed;
    meta["first_episode_seed"] = run.learn.first_episode_seed;
    meta["episodes_requested"] = run.episodes;
    writeOut(out / "run_meta.json", meta.dump(2) + "\n", context);

    warnIntegrity(counts, context);
    context.out << "learn: " << episodes_run << " of " << run.episodes << " episodes, "
                << session.voidedEpisodes() << " voided, " << counts.reproduce_failures
                << " reproduce failures, " << counts.diverged_runs << " diverged runs\n";
    return modeExit(counts.reproduce_failures > 0, counts.diverged_runs > 0,
                    session.voidedEpisodes() > 0);
}

int runMode(const CliOptions& options, const ModeContext& context) {
    try {
        switch (options.mode.value()) {
            case RunnerMode::Learn:
                return learnMode(options, context);
            case RunnerMode::Pilot:
                return pilotMode(options, context);
            case RunnerMode::Evaluate:
                return evaluateMode(options, context);
            case RunnerMode::Deviations:
                return deviationsMode(options, context);
        }
        fail("unknown mode");
    } catch (const std::exception& e) {
        context.err << "runner: " << e.what() << '\n';
        return kExitUsage;
    }
}

}  // namespace equilibrium::runner
