// --mode learn, pilot, evaluate and deviations (ADR-011 s8, s9). Everything runs on small
// seeds through an injected manifest, or on the plumbing seeds 1,950-1,999. The guard's
// acceptance of the real learn block is tested through checkLearnSeeds only.
#include <catch2/catch_approx.hpp>
#include <catch2/catch_test_macros.hpp>

#include <nlohmann/json.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <functional>
#include <limits>
#include <map>
#include <set>
#include <span>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <tuple>
#include <utility>
#include <variant>
#include <vector>

#include "../core/diverge_fixture.hpp"
#include "../core/learn_test_config.hpp"
#include "cli.hpp"
#include "equilibrium/learn/frozen.hpp"
#include "equilibrium/learn/payoff.hpp"
#include "equilibrium/learn/run.hpp"
#include "equilibrium/learn/strategy_grid.hpp"
#include "equilibrium/rng.hpp"
#include "equilibrium_io/config_json.hpp"
#include "equilibrium_io/learn_json.hpp"
#include "mode_files.hpp"
#include "modes.hpp"
#include "output.hpp"
#include "parallel.hpp"
#include "seed_manifest.hpp"
#include "temp_dir.hpp"

namespace er = equilibrium::runner;
namespace fs = std::filesystem;
using Json = nlohmann::ordered_json;
using equilibrium::Config;
using equilibrium::EngineStatus;
using equilibrium::LearnConfig;
using equilibrium::PayoffEstimator;
using equilibrium::RunOutcome;
using equilibrium::test::slurp;
using equilibrium::test::snapshotDir;
using equilibrium::test::spit;
using equilibrium::test::TempDir;

namespace {

const std::vector<std::size_t> kSeats = equilibrium::learn_test::kSeats;  // 1 and 3

er::SeedManifest testManifest() {
    const auto parsed = er::parseSeedManifest(R"({
        "reserved": [[50000, 50999], [51000, 59999]], "test_from": 1000000,
        "modes": {"learn": [[0, 999], [60000, 99999]], "plumbing": [[100, 199], [1950, 1999]],
                  "pilot": [[1, 99]], "shadow": [], "evaluate": [[200, 299]],
                  "deviations": [[200, 299], [300, 599]]}})");
    REQUIRE(parsed.error == "");
    return *parsed.manifest;
}

// A temp directory with the base config on disk, the injected manifest and the streams.
struct Harness {
    explicit Harness(const std::string& name, const Config& config_ = equilibrium::learn_test::base())
        : dir(name), config(config_) {
        spit(config_path(), equilibrium::io::toJson(config));
        spit(thresholds(), "thresholds\n");
    }

    [[nodiscard]] std::string path(const std::string& name) const {
        return (dir.path() / name).string();
    }
    [[nodiscard]] std::string config_path() const { return path("config.json"); }
    [[nodiscard]] std::string thresholds() const { return path("thresholds.md"); }

    er::ModeContext context() {
        out.str("");
        err.str("");
        return er::ModeContext{manifest, thresholds(), "abc123", "0.1.0", out, err, run_batch};
    }

    // Parses a command line and runs it.
    int run(const std::vector<std::string>& args) {
        const std::vector<std::string_view> views(args.begin(), args.end());
        const auto parsed = er::parseArgs(views);
        INFO("parse error: " << parsed.error);
        REQUIRE(parsed.error == "");
        return er::runMode(parsed.options, context());
    }

    TempDir dir;
    Config config;
    er::SeedManifest manifest = testManifest();
    std::ostringstream out;
    std::ostringstream err;
    std::function<std::vector<RunOutcome>(std::span<const Config>, unsigned)> run_batch;
};

LearnConfig learnConfig(std::uint64_t first_seed = 100, double scale = 500.0) {
    LearnConfig learn;
    learn.learning_seats = kSeats;
    learn.learning_seed = 11;
    learn.first_episode_seed = first_seed;
    learn.estimator = PayoffEstimator::Edge;
    learn.eta = 0.0;
    learn.scale = scale;
    return learn;
}

std::string learnHash(const LearnConfig& learn) {
    return er::hex16(er::fnv1a64(equilibrium::io::toJson(learn)));
}

std::vector<Json> jsonLines(const std::string& text) {
    std::vector<Json> lines;
    std::istringstream in(text);
    for (std::string line; std::getline(in, line);) {
        lines.push_back(Json::parse(line));
    }
    return lines;
}

std::vector<std::string> keys(const Json& object) {
    std::vector<std::string> names;
    for (const auto& item : object.items()) {
        names.push_back(item.key());
    }
    return names;
}

er::LearnRun learnRunOf(Harness& h, const std::string& out, std::int64_t episodes = 3,
                        bool plumbing = false, unsigned threads = 1) {
    return er::LearnRun{h.config,   learnConfig(plumbing ? 1950 : 100), episodes,
                        plumbing,   h.path(out),                        threads};
}

// Made-up mixes of the two learners of the small config.
std::vector<std::vector<double>> smallMixes() {
    std::vector<double> first(12, 0.0);
    first[0] = 1.0;
    first[7] = 3.0;
    return {first, std::vector<double>(12, 1.0 / 12.0)};
}

// A final.json for the harness's config.
std::string mixesText(const Harness& h, bool synthetic, double scale = 500.0,
                      bool complete = true,
                      const std::vector<std::size_t>& seats = kSeats,
                      const std::vector<std::vector<double>>& mixes = smallMixes()) {
    er::Provenance p;
    p.learning_seats = seats;
    p.config_hash = er::configHash(h.config);
    p.learn_hash = learnHash(learnConfig(100, scale));
    p.learning_seed = 11;
    p.scale = scale;
    p.estimator = "edge";
    p.episodes_requested = 4;
    p.git_commit = "abc123";
    p.synthetic = synthetic;
    er::FinalState state;
    state.complete = complete;
    state.episodes_run = 4;
    state.average_mixes = mixes;
    state.played_frequencies = state.average_mixes;
    state.cumulative_regrets = state.average_mixes;
    return er::finalJson(p, state);
}

// An episodes.jsonl whose non-voided profiles are (0, 0) and (1, 1), with a voided (2, 2).
std::string episodesText(const Harness& h, bool synthetic) {
    er::Provenance p;
    p.learning_seats = kSeats;
    p.config_hash = er::configHash(h.config);
    p.learn_hash = learnHash(learnConfig());
    p.learning_seed = 11;
    p.scale = 500.0;
    p.estimator = "edge";
    p.episodes_requested = 3;
    p.git_commit = "abc123";
    p.synthetic = synthetic;
    std::string text = er::episodesHeaderLine(p);
    for (const auto& [e, k, voided] : std::array<std::tuple<int, std::size_t, bool>, 3>{
             {{0, 0, false}, {1, 2, true}, {2, 1, false}}}) {
        er::EpisodeRecord r;
        r.episode = e;
        r.profile = {k, k};
        r.voided = voided;
        r.u = {std::vector<double>(12, 0.0), std::vector<double>(12, 0.0)};
        r.u_other = r.u;
        r.mixes = r.u;
        text += er::episodeLine(r);
    }
    return text;
}

const std::vector<double>& uniformMix() {
    static const std::vector<double> mix(12, 1.0 / 12.0);
    return mix;
}

double sampleSd(const std::vector<double>& x) {
    double mean = 0.0;
    for (const double v : x) {
        mean += v;
    }
    mean /= static_cast<double>(x.size());
    double sum = 0.0;
    for (const double v : x) {
        sum += (v - mean) * (v - mean);
    }
    return std::sqrt(sum / static_cast<double>(x.size() - 1));
}

}  // namespace

// --- learn ------------------------------------------------------------------------------

TEST_CASE("learn seeds start at 60000 outside plumbing and stay in 1950-1999 in plumbing",
          "[modes][learn]") {
    const auto real = er::loadSeedManifest(std::string(er::defaultSeedManifestPath()));
    REQUIRE(real.error == "");
    const er::SeedManifest& m = *real.manifest;
    CHECK(er::checkLearnSeeds(m, false, 60'000, 1) == "");
    CHECK(er::checkLearnSeeds(m, false, 60'000, 40'000) == "");
    CHECK(er::checkLearnSeeds(m, false, 60'000, 40'001) != "");
    CHECK(er::checkLearnSeeds(m, false, 60'000, 0) != "");
    CHECK(er::checkLearnSeeds(m, false, 60'001, 1).find("60000") != std::string::npos);
    CHECK(er::checkLearnSeeds(m, false, 59'999, 1).find("60000") != std::string::npos);
    CHECK(er::checkLearnSeeds(m, false, 1'950, 1).find("60000") != std::string::npos);

    CHECK(er::checkLearnSeeds(m, true, 1'950, 50) == "");
    CHECK(er::checkLearnSeeds(m, true, 1'999, 1) == "");
    CHECK(er::checkLearnSeeds(m, true, 1'949, 1) != "");
    CHECK(er::checkLearnSeeds(m, true, 1'950, 51) != "");
    CHECK(er::checkLearnSeeds(m, true, 2'000, 1) != "");
    // A plumbing interval of the manifest, but not a learning one (ADR-011 s3).
    CHECK(er::checkLearnSeeds(m, true, 1'600, 1) != "");
    CHECK(er::checkLearnSeeds(m, true, 60'000, 1) != "");
    CHECK(er::checkLearnSeeds(m, true, std::numeric_limits<std::uint64_t>::max(), 2) != "");
}

TEST_CASE("a learn run writes clip.json, episodes.jsonl, final.json and run_meta.json",
          "[modes][learn]") {
    Harness h("learn_files");
    const LearnConfig learn = learnConfig();
    REQUIRE(er::learnRun(learnRunOf(h, "out"), h.context()) == 0);
    INFO(h.err.str());
    const auto files = snapshotDir(h.dir.path() / "out");
    REQUIRE(files.size() == 4);

    const auto lines = jsonLines(files.at("episodes.jsonl"));
    REQUIRE(lines.size() == 4);
    const Json& header = lines[0];
    CHECK(header.at("learning_seats") == Json(kSeats));
    CHECK(header.at("config_hash") == er::configHash(h.config));
    CHECK(header.at("learn_hash") == learnHash(learn));
    CHECK(header.at("learning_seed") == 11);
    CHECK(header.at("scale") == 500.0);
    CHECK(header.at("estimator") == "edge");
    CHECK(header.at("episodes_requested") == 3);
    CHECK(header.at("git_commit") == "abc123");
    CHECK_FALSE(header.contains("synthetic"));

    double max_abs_u = 0.0;
    for (std::size_t e = 0; e < 3; ++e) {
        const Json& line = lines[e + 1];
        CHECK(keys(line) == std::vector<std::string>{"episode", "seed", "profile", "u", "u_other",
                                                     "mixes", "clips", "integrity", "conserved",
                                                     "voided"});
        CHECK(line.at("episode") == e);
        CHECK(line.at("seed") == 100 + e);
        CHECK(line.at("voided") == false);
        CHECK(line.at("conserved") == true);
        REQUIRE(line.at("u").size() == 2);
        REQUIRE(line.at("u_other").size() == 2);
        CHECK(line.at("u")[1].size() == 12);
        CHECK(line.at("u") != line.at("u_other"));
        for (const Json& row : line.at("u")) {
            for (const Json& u : row) {
                max_abs_u = std::max(max_abs_u, std::abs(u.get<double>()));
            }
        }
    }
    CHECK(lines[1].at("mixes")[0] == Json(uniformMix()));  // the mix in force at the draw

    const Json clip = Json::parse(files.at("clip.json"));
    CHECK(keys(clip) == std::vector<std::string>{
                            "scale", "evaluations", "clipped_high", "clipped_low", "clip_rate",
                            "max_abs_u", "episodes_requested", "episodes_run", "voided_episodes",
                            "reproduce_failures", "diverged_runs", "integrity", "conserved"});
    CHECK(clip.at("diverged_runs") == 0);
    CHECK(clip.at("evaluations") == 3 * 24);
    CHECK(clip.at("max_abs_u") == max_abs_u);
    CHECK(clip.at("reproduce_failures") == 0);
    CHECK(clip.at("integrity") ==
          Json{{"maker_marketable", 0}, {"rejected_orders", 0}, {"rejected_cancels", 0}});
    CHECK(clip.at("conserved") == true);
    CHECK(clip.at("clip_rate").get<double>() ==
          Catch::Approx((clip.at("clipped_high").get<double>() +
                         clip.at("clipped_low").get<double>()) /
                        72.0));

    const Json final_json = Json::parse(files.at("final.json"));
    for (const char* key : {"learning_seats", "config_hash", "learn_hash", "learning_seed",
                            "scale", "estimator", "episodes_requested", "git_commit"}) {
        INFO(key);
        CHECK(final_json.at(key) == header.at(key));
    }
    CHECK(final_json.at("complete") == true);
    CHECK(final_json.at("episodes_run") == 3);
    CHECK(final_json.at("voided_episodes") == 0);
    CHECK(final_json.at("reproduce_failures") == 0);
    for (const char* key : {"average_mixes", "played_frequencies", "cumulative_regrets"}) {
        INFO(key);
        REQUIRE(final_json.at(key).size() == 2);
        CHECK(final_json.at(key)[0].size() == 12);
    }
    CHECK(final_json.at("clips").at("evaluations") == 72);

    const Json meta = Json::parse(files.at("run_meta.json"));
    CHECK(meta.at("mode") == "learn");
    CHECK(meta.at("git_commit") == "abc123");
    CHECK(meta.at("config_hash") == er::configHash(h.config));
    CHECK(meta.at("learn_hash") == learnHash(learn));
    CHECK(meta.at("learning_seed") == 11);
    CHECK(meta.at("seed_manifest_hash") == er::hex16(er::fnv1a64(h.manifest.text)));

    // Both files are what the other modes read.
    er::EpisodesFile episodes;
    CHECK(er::parseEpisodesFile(files.at("episodes.jsonl"), episodes) == "");
    er::MixesFile mixes;
    CHECK(er::parseMixesFile(files.at("final.json"), mixes) == "");
}

TEST_CASE("the output of a learn run does not depend on --threads", "[modes][learn]") {
    Harness h("learn_threads");
    REQUIRE(er::learnRun(learnRunOf(h, "one"), h.context()) == 0);
    REQUIRE(er::learnRun(learnRunOf(h, "four", 3, false, 4), h.context()) == 0);
    CHECK(snapshotDir(h.dir.path() / "one") == snapshotDir(h.dir.path() / "four"));
}

TEST_CASE("a plumbing learn run writes timing, integrity and profiles only", "[modes][learn]") {
    Harness h("learn_plumbing");
    REQUIRE(er::learnRun(learnRunOf(h, "out", 2, true), h.context()) == 0);
    const auto files = snapshotDir(h.dir.path() / "out");
    REQUIRE(files.size() == 2);
    const Json plumbing = Json::parse(files.at("plumbing.json"));
    CHECK(keys(plumbing) ==
          std::vector<std::string>{"learning_seats", "config_hash", "learn_hash",
                                   "episodes_requested", "git_commit", "complete",
                                   "wall_time_seconds", "engine_runs", "episodes_run",
                                   "voided_episodes", "reproduce_failures", "diverged_runs",
                                   "integrity", "conserved", "seeds", "profiles"});
    CHECK(plumbing.at("diverged_runs") == 0);
    CHECK(plumbing.at("complete") == true);
    CHECK(plumbing.at("engine_runs") == 2 * 25);
    CHECK(plumbing.at("seeds") == Json{1950, 1951});
    CHECK(plumbing.at("profiles").size() == 2);
    CHECK(plumbing.at("profiles")[0].size() == 2);
    CHECK(plumbing.at("wall_time_seconds").get<double>() >= 0.0);
    for (const auto& [name, text] : files) {
        INFO(name);
        for (const char* banned : {"\"u\"", "u_other", "mixes", "regret", "max_abs_u",
                                   "clip", "scale", "played_frequencies"}) {
            INFO(banned);
            CHECK(text.find(banned) == std::string::npos);
        }
    }
}

TEST_CASE("a reproduce failure stops the learn run and leaves it incomplete", "[modes][learn]") {
    Harness h("learn_reproduce");
    int calls = 0;
    h.run_batch = [&calls](std::span<const Config> configs, unsigned threads) {
        auto runs = er::runAll(configs, threads);
        if (++calls == 2) {
            ++runs.front().stats.orders_submitted;  // the played run is not reproduced
        }
        return runs;
    };
    CHECK(er::learnRun(learnRunOf(h, "out"), h.context()) == 2);
    CHECK(calls == 2);
    CHECK(h.err.str().find("reproduce") != std::string::npos);
    const auto files = snapshotDir(h.dir.path() / "out");
    CHECK(Json::parse(files.at("clip.json")).at("reproduce_failures").get<int>() > 0);
    CHECK(Json::parse(files.at("final.json")).at("complete") == false);
    er::MixesFile mixes;
    CHECK(er::parseMixesFile(files.at("final.json"), mixes).find("incomplete") !=
          std::string::npos);
    er::EpisodesFile episodes;
    CHECK(er::parseEpisodesFile(files.at("episodes.jsonl"), episodes).find("incomplete") !=
          std::string::npos);
    CHECK(jsonLines(files.at("episodes.jsonl")).size() == 2);  // header and episode 0
}

TEST_CASE("a halted episode is voided, counted and reported by exit code 3", "[modes][learn]") {
    Harness h("learn_halt");
    int calls = 0;
    h.run_batch = [&calls](std::span<const Config> configs, unsigned threads) {
        auto runs = er::runAll(configs, threads);
        if (++calls == 1) {
            for (RunOutcome& run : runs) {
                run.status = EngineStatus::LedgerOverflow;
            }
        }
        return runs;
    };
    CHECK(er::learnRun(learnRunOf(h, "out"), h.context()) == 3);
    const auto files = snapshotDir(h.dir.path() / "out");
    const auto lines = jsonLines(files.at("episodes.jsonl"));
    REQUIRE(lines.size() == 4);
    CHECK(lines[1].at("voided") == true);
    CHECK(lines[2].at("voided") == false);
    CHECK(Json::parse(files.at("clip.json")).at("voided_episodes") == 1);
    CHECK(Json::parse(files.at("clip.json")).at("evaluations") == 2 * 24);
    CHECK(Json::parse(files.at("final.json")).at("voided_episodes") == 1);
    CHECK(Json::parse(files.at("final.json")).at("complete") == true);
}

TEST_CASE("learn mode refuses before any run and creates nothing", "[modes][learn]") {
    Harness h("learn_refusals");
    int calls = 0;
    h.run_batch = [&calls](std::span<const Config>, unsigned) -> std::vector<RunOutcome> {
        ++calls;
        throw std::runtime_error("no run expected");
    };
    spit(h.path("small.json"), equilibrium::io::toJson(learnConfig(100)));
    spit(h.path("good.json"), equilibrium::io::toJson(learnConfig(60'000)));
    spit(h.path("plumb.json"), equilibrium::io::toJson(learnConfig(1600)));
    LearnConfig wrong_seats = learnConfig(60'000);
    wrong_seats.learning_seats = {0};
    spit(h.path("seats.json"), equilibrium::io::toJson(wrong_seats));
    fs::create_directories(h.dir.path() / "exists");

    const auto learn = [&h](const std::string& file, const std::string& out,
                            std::vector<std::string> extra = {}) {
        std::vector<std::string> args{"--mode",     "learn",      "--config", h.config_path(),
                                      "--learn",    h.path(file), "--episodes", "2",
                                      "--out",      h.path(out)};
        args.insert(args.end(), extra.begin(), extra.end());
        return h.run(args);
    };
    const auto refused = [&](int code, const std::string& message) {
        INFO("stderr: " << h.err.str());
        CHECK(code == 2);
        CHECK(h.err.str().find(message) != std::string::npos);
        CHECK_FALSE(fs::exists(h.dir.path() / "out"));
    };
    refused(learn("small.json", "out"), "60000");
    refused(learn("plumb.json", "out", {"--plumbing"}), "1950");
    refused(learn("seats.json", "out"), "learning_seats");
    refused(learn("absent.json", "out"), "absent.json");
    refused(learn("good.json", "out", {"--expect-config-hash", "0000000000000000"}),
            "config hash");
    refused(learn("good.json", "out", {"--expect-learn-hash", "0000000000000000"}),
            "learn hash");
    CHECK(learn("good.json", "exists") == 2);
    CHECK(h.err.str().find("already exists") != std::string::npos);
    CHECK(fs::is_empty(h.dir.path() / "exists"));
    CHECK(calls == 0);
}

// --- pilot ------------------------------------------------------------------------------

TEST_CASE("pilot mode writes the equilibrium-pilot-1 file and nothing about payoff means",
          "[modes][pilot]") {
    Harness h("pilot_file");
    const double eta = 0.25;
    REQUIRE(h.run({"--mode", "pilot", "--config", h.config_path(), "--learning-seats", "1,3",
                   "--eta", "0.25", "--seeds", "1..3", "--out", h.path("out")}) == 0);
    const auto files = snapshotDir(h.dir.path() / "out");
    REQUIRE(files.size() == 2);
    const Json pilot = Json::parse(files.at("pilot.json"));
    CHECK(keys(pilot) == std::vector<std::string>{"format", "provenance", "counts", "learners"});
    CHECK(pilot.at("format") == "equilibrium-pilot-1");
    CHECK(pilot.at("provenance") == Json{{"git_commit", "abc123"},
                                         {"config_hash", er::configHash(h.config)},
                                         {"learning_seats", kSeats},
                                         {"eta", eta},
                                         {"steps", h.config.run.steps},
                                         {"seeds", {1, 2, 3}}});
    CHECK(pilot.at("counts") == Json{{"halted", 0},
                                     {"reproduce_failures", 0},
                                     {"diverged_runs", 0},
                                     {"maker_marketable", 0},
                                     {"rejected_orders", 0},
                                     {"rejected_cancels", 0},
                                     {"conservation_failures", 0}});

    // The same numbers from the core alone.
    // u[estimator][learner][k][seed]
    std::vector<std::vector<std::vector<std::vector<double>>>> u(
        2, std::vector<std::vector<std::vector<double>>>(
               2, std::vector<std::vector<double>>(12)));
    const std::vector<std::vector<double>> mixes(2, uniformMix());
    for (std::uint64_t seed = 1; seed <= 3; ++seed) {
        const auto profile = equilibrium::drawProfile(kSeats, mixes, seed);
        const auto configs = equilibrium::profileConfigs(h.config, kSeats, profile, seed);
        for (std::size_t i = 0; i < 2; ++i) {
            for (std::size_t k = 0; k < 12; ++k) {
                const RunOutcome run = equilibrium::runSummaries(configs[1 + 12 * i + k]);
                const auto& seat = run.summaries[kSeats[i] + 1];
                u[0][i][k].push_back(equilibrium::payoff(seat, PayoffEstimator::Edge, eta));
                u[1][i][k].push_back(equilibrium::payoff(seat, PayoffEstimator::PnlFund, eta));
            }
        }
    }
    REQUIRE(pilot.at("learners").size() == 2);
    for (std::size_t i = 0; i < 2; ++i) {
        const Json& learner = pilot.at("learners")[i];
        CHECK(keys(learner) == std::vector<std::string>{"seat", "pairs", "edge", "pnl_fund"});
        CHECK(learner.at("seat") == kSeats[i]);
        REQUIRE(learner.at("pairs").size() == 66);
        std::size_t p = 0;
        for (std::size_t k = 0; k < 12; ++k) {
            for (std::size_t kp = k + 1; kp < 12; ++kp, ++p) {
                const Json& pair = learner.at("pairs")[p];
                INFO("learner " << i << " pair " << k << "," << kp);
                CHECK(keys(pair) ==
                      std::vector<std::string>{"k", "kp", "sd_edge", "sd_pnl_fund"});
                CHECK(pair.at("k") == k);
                CHECK(pair.at("kp") == kp);
                for (std::size_t x = 0; x < 2; ++x) {
                    std::vector<double> diff;
                    for (std::size_t s = 0; s < 3; ++s) {
                        diff.push_back(u[x][i][k][s] - u[x][i][kp][s]);
                    }
                    CHECK(pair.at(x == 0 ? "sd_edge" : "sd_pnl_fund").get<double>() ==
                          Catch::Approx(sampleSd(diff)).margin(1e-9));
                }
            }
        }
        for (std::size_t x = 0; x < 2; ++x) {
            double hi = -std::numeric_limits<double>::infinity();
            double lo = std::numeric_limits<double>::infinity();
            for (const auto& per_k : u[x][i]) {
                for (const double v : per_k) {
                    hi = std::max(hi, v);
                    lo = std::min(lo, v);
                }
            }
            const Json& extrema = learner.at(x == 0 ? "edge" : "pnl_fund");
            CHECK(keys(extrema) == std::vector<std::string>{"max_u", "min_u"});
            CHECK(extrema.at("max_u") == hi);
            CHECK(extrema.at("min_u") == lo);
        }
    }

    const Json meta = Json::parse(files.at("run_meta.json"));
    CHECK(keys(meta) == std::vector<std::string>{"mode", "git_commit", "version", "config_hash",
                                                 "seed_manifest_hash", "seeds", "complete"});
    CHECK(meta.at("complete") == true);

    REQUIRE(h.run({"--mode", "pilot", "--config", h.config_path(), "--learning-seats", "1,3",
                   "--eta", "0.25", "--seeds", "1..3", "--threads", "4", "--out",
                   h.path("four")}) == 0);
    CHECK(snapshotDir(h.dir.path() / "four") == files);
}

TEST_CASE("pilot mode refuses before any run and reports worker and reproduce failures",
          "[modes][pilot]") {
    Harness h("pilot_refusals");
    int calls = 0;
    h.run_batch = [&calls](std::span<const Config>, unsigned) -> std::vector<RunOutcome> {
        ++calls;
        throw std::runtime_error("worker boom");
    };
    const auto pilot = [&h](const std::string& seats, const std::string& eta,
                            const std::string& seeds, const std::string& out) {
        return h.run({"--mode", "pilot", "--config", h.config_path(), "--learning-seats", seats,
                      "--eta", eta, "--seeds", seeds, "--out", h.path(out)});
    };
    const auto refused = [&](int code, const std::string& message) {
        INFO("stderr: " << h.err.str());
        CHECK(code == 2);
        CHECK(h.err.str().find(message) != std::string::npos);
        CHECK_FALSE(fs::exists(h.dir.path() / "out"));
    };
    refused(pilot("3,1", "0", "1..3", "out"), "learning_seats");
    refused(pilot("1,1", "0", "1..3", "out"), "learning_seats");
    refused(pilot("1,9", "0", "1..3", "out"), "learning_seats");
    refused(pilot("0", "0", "1..3", "out"), "learning_seats");
    refused(pilot("1,3", "-1", "1..3", "out"), "eta");
    refused(pilot("1,3", "inf", "1..3", "out"), "eta");
    refused(pilot("1,3", "0", "99..101", "out"), "not inside");
    refused(pilot("1,3", "0", "5..5", "out"), "two seeds");
    fs::create_directories(h.dir.path() / "exists");
    CHECK(pilot("1,3", "0", "1..3", "exists") == 2);
    CHECK(fs::is_empty(h.dir.path() / "exists"));
    // A plumbing pilot would be a second output path (ADR-011 s8): refused by the parser and
    // by the mode itself.
    er::CliOptions options;
    options.mode = er::RunnerMode::Pilot;
    options.plumbing = true;
    options.config_path = h.config_path();
    options.out_dir = h.path("out");
    options.learning_seats = kSeats;
    options.eta = 0.0;
    options.seeds = er::SeedRange{1, 3};
    refused(er::runMode(options, h.context()), "--plumbing");
    CHECK(calls == 0);

    // An exception in a batch ends the mode with a message and a non-zero exit.
    CHECK(pilot("1,3", "0", "1..3", "boom") == 2);
    CHECK(h.err.str().find("worker boom") != std::string::npos);
    CHECK_FALSE(fs::exists(h.dir.path() / "boom" / "pilot.json"));

    h.run_batch = [](std::span<const Config> configs, unsigned threads) {
        auto runs = er::runAll(configs, threads);
        ++runs.front().stats.orders_submitted;
        return runs;
    };
    CHECK(pilot("1,3", "0", "1..3", "reproduce") == 2);
    const Json counts =
        Json::parse(slurp(h.dir.path() / "reproduce" / "pilot.json")).at("counts");
    CHECK(counts.at("reproduce_failures") == 2 * 3);  // learners x seeds
}

// --- evaluate and deviations --------------------------------------------------------------

TEST_CASE("evaluate mode runs the drawn profile of every seed with the full logs",
          "[modes][evaluate]") {
    Harness h("evaluate_files");
    spit(h.path("mixes.json"), mixesText(h, true));
    REQUIRE(h.run({"--mode", "evaluate", "--plumbing", "--config", h.config_path(), "--mixes",
                   h.path("mixes.json"), "--seeds", "100..102", "--out", h.path("out")}) == 0);
    const auto files = snapshotDir(h.dir.path() / "out");
    er::MixesFile mixes;
    REQUIRE(er::parseMixesFile(mixesText(h, true), mixes) == "");
    for (std::uint64_t seed = 100; seed <= 102; ++seed) {
        const std::string dir = "seed_" + std::to_string(seed) + "/";
        for (const char* name : {"run_meta.json", "market.csv", "agents.csv", "trades.csv",
                                 "parents.csv", "quotes.csv"}) {
            INFO(dir << name);
            CHECK(files.contains(dir + name));
        }
        const auto profile = equilibrium::drawProfile(kSeats, mixes.mixes, seed);
        CHECK((profile[0] == 0 || profile[0] == 7));
        const Config expected =
            equilibrium::profileConfigs(h.config, kSeats, profile, seed).front();
        const Json meta = Json::parse(files.at(dir + "run_meta.json"));
        CHECK(meta.at("config") == Json::parse(equilibrium::io::toJson(expected)));
        CHECK(meta.at("dealers").size() == 2);
        // Two dealers, 60 steps.
        const std::string& quotes = files.at(dir + "quotes.csv");
        CHECK(std::count(quotes.begin(), quotes.end(), '\n') == 1 + 2 * 60);
    }
    CHECK(files.size() == 2 + 3 * 6);
    CHECK(files.at("summary.csv").rfind("seed,agent,", 0) == 0);
    CHECK(files.at("summary.csv").find("\n102,4,") != std::string::npos);

    const Json meta = Json::parse(files.at("run_meta.json"));
    CHECK(meta.at("mode") == "evaluate");
    CHECK(meta.at("plumbing") == true);
    CHECK(meta.at("config_hash") == er::configHash(h.config));
    CHECK(meta.at("input_hash") == er::hex16(er::fnv1a64(mixesText(h, true))));
    CHECK(meta.at("learn_hash") == learnHash(learnConfig()));
    CHECK(meta.at("learning_seats") == Json(kSeats));
    CHECK(meta.at("seed_manifest_hash") == er::hex16(er::fnv1a64(h.manifest.text)));
    CHECK(meta.at("thresholds_hash") == er::hex16(er::fnv1a64("thresholds\n")));
    CHECK(meta.at("seeds") == Json{{"first", 100}, {"last", 102}});
    CHECK(meta.at("diverged_runs") == 0);

    REQUIRE(h.run({"--mode", "evaluate", "--plumbing", "--config", h.config_path(), "--mixes",
                   h.path("mixes.json"), "--seeds", "100..102", "--threads", "4", "--out",
                   h.path("four")}) == 0);
    CHECK(snapshotDir(h.dir.path() / "four") == files);

    REQUIRE(h.run({"--mode", "evaluate", "--plumbing", "--config", h.config_path(), "--mixes",
                   h.path("mixes.json"), "--seeds", "100..100", "--log", "summary", "--out",
                   h.path("summary")}) == 0);
    const auto summary = snapshotDir(h.dir.path() / "summary");
    CHECK(summary.size() == 3);
    CHECK(summary.contains("seed_100/run_meta.json"));
}

TEST_CASE("evaluate and deviations refuse an input that does not fit, before any run",
          "[modes][evaluate]") {
    Harness h("evaluate_refusals");
    int calls = 0;
    h.run_batch = [&calls](std::span<const Config>, unsigned) -> std::vector<RunOutcome> {
        ++calls;
        throw std::runtime_error("no run expected");
    };
    Config other = h.config;
    other.run.steps = 61;
    spit(h.path("other.json"), equilibrium::io::toJson(other));
    const std::string real = mixesText(h, false);
    spit(h.path("real.json"), real);
    spit(h.path("synthetic.json"), mixesText(h, true));
    spit(h.path("incomplete.json"), mixesText(h, false, 500.0, false));
    spit(h.path("truncated.json"), real.substr(0, real.size() - 20));
    // Complete, and different from the accepted run in S only.
    spit(h.path("other_s.json"), mixesText(h, false, 600.0));
    spit(h.path("episodes.jsonl"), episodesText(h, false));
    const std::string episodes = episodesText(h, false);
    spit(h.path("cut.jsonl"), episodes.substr(0, episodes.size() - 20));
    const std::string hash = learnHash(learnConfig());

    for (const std::string mode : {"evaluate", "deviations"}) {
        INFO(mode);
        struct Case {
            std::string input;
            std::string config = "config.json";
            std::string seeds = "200..201";
            std::string learn_hash;
            bool plumbing = false;
            std::string message;
        };
        std::vector<Case> cases{
            {"real.json", "other.json", "200..201", hash, false, "config hash"},
            {"incomplete.json", "config.json", "200..201", hash, false, "incomplete"},
            {"truncated.json", "config.json", "200..201", hash, false, "mixes"},
            {"synthetic.json", "config.json", "200..201", hash, false, "synthetic"},
            {"real.json", "config.json", "100..101", "", true, "synthetic"},
            {"real.json", "config.json", "200..201", "", false, "--expect-learn-hash"},
            {"real.json", "config.json", "200..201", "0000000000000000", false, "learn hash"},
            {"other_s.json", "config.json", "200..201", hash, false, "learn hash"},
            {"synthetic.json", "config.json", "100..101", "0000000000000000", true,
             "learn hash"},
            {"real.json", "config.json", "100..101", hash, false, "not inside"},
            {"synthetic.json", "config.json", "200..201", "", true, "not inside"},
        };
        for (const Case& c : cases) {
            std::vector<std::string> args{"--mode",  mode,    "--config",      h.path(c.config),
                                          "--mixes", h.path(c.input), "--seeds", c.seeds,
                                          "--out",   h.path("out")};
            if (mode == "deviations") {
                args.insert(args.end(), {"--source", "frozen"});
            }
            if (!c.learn_hash.empty()) {
                args.insert(args.end(), {"--expect-learn-hash", c.learn_hash});
            }
            if (c.plumbing) {
                args.push_back("--plumbing");
            }
            const int code = h.run(args);
            INFO(c.input << " " << c.seeds << ": " << h.err.str());
            CHECK(code == 2);
            CHECK(h.err.str().find(c.message) != std::string::npos);
            CHECK_FALSE(fs::exists(h.dir.path() / "out"));
        }
    }

    const auto joint = [&](const std::string& input) {
        return h.run({"--mode", "deviations", "--source", "joint", "--config", h.config_path(),
                      "--episodes-file", h.path(input), "--seeds", "200..201",
                      "--expect-learn-hash", hash, "--out", h.path("out")});
    };
    CHECK(joint("cut.jsonl") == 2);
    CHECK(h.err.str().find("incomplete") != std::string::npos);
    CHECK_FALSE(fs::exists(h.dir.path() / "out"));

    // Outside plumbing the thresholds file must exist.
    fs::remove(h.thresholds());
    CHECK(h.run({"--mode", "evaluate", "--config", h.config_path(), "--mixes",
                 h.path("real.json"), "--seeds", "200..201", "--expect-learn-hash", hash,
                 "--out", h.path("out")}) == 2);
    CHECK(h.err.str().find("thresholds") != std::string::npos);
    CHECK_FALSE(fs::exists(h.dir.path() / "out"));

    fs::create_directories(h.dir.path() / "exists");
    CHECK(h.run({"--mode", "evaluate", "--plumbing", "--config", h.config_path(), "--mixes",
                 h.path("synthetic.json"), "--seeds", "100..101", "--out",
                 h.path("exists")}) == 2);
    CHECK(h.err.str().find("already exists") != std::string::npos);
    CHECK(fs::is_empty(h.dir.path() / "exists"));
    CHECK(calls == 0);
}

TEST_CASE("an accepted evaluate outside plumbing records the thresholds file",
          "[modes][evaluate]") {
    Harness h("evaluate_real");
    spit(h.path("real.json"), mixesText(h, false));
    REQUIRE(h.run({"--mode", "evaluate", "--config", h.config_path(), "--mixes",
                   h.path("real.json"), "--seeds", "200..200", "--log", "summary",
                   "--expect-learn-hash", learnHash(learnConfig()), "--expect-config-hash",
                   er::configHash(h.config), "--out", h.path("out")}) == 0);
    const Json meta = Json::parse(slurp(h.dir.path() / "out" / "run_meta.json"));
    CHECK(meta.at("plumbing") == false);
    CHECK(meta.at("thresholds_hash") == er::hex16(er::fnv1a64("thresholds\n")));
}

TEST_CASE("evaluate runs test seeds only inside the manifest's test interval, and no other mode does",
          "[modes][evaluate]") {
    Harness h("evaluate_test_interval");
    spit(h.path("real.json"), mixesText(h, false));
    spit(h.path("synthetic.json"), mixesText(h, true));
    const std::string hash = learnHash(learnConfig());
    const auto evaluate = [&](const std::string& seeds, const std::string& out) {
        return h.run({"--mode", "evaluate", "--config", h.config_path(), "--mixes",
                      h.path("real.json"), "--seeds", seeds, "--log", "summary",
                      "--expect-learn-hash", hash, "--out", h.path(out)});
    };
    // Without an interval every test seed is refused.
    CHECK(evaluate("1000000..1000001", "closed") == 2);
    CHECK(h.err.str().find("test seeds") != std::string::npos);

    const auto parsed = er::parseSeedManifest(R"({
        "reserved": [[50000, 50999]], "test_from": 1000000,
        "test_interval": [1000000, 1000001],
        "modes": {"learn": [[60000, 99999]], "plumbing": [[100, 199]], "pilot": [[1, 99]],
                  "shadow": [], "evaluate": [[200, 299]], "deviations": [[200, 299]]}})");
    REQUIRE(parsed.error == "");
    h.manifest = *parsed.manifest;
    REQUIRE(evaluate("1000000..1000001", "open") == 0);
    CHECK_FALSE(Json::parse(slurp(h.dir.path() / "open" / "run_meta.json"))
                    .contains("diverged_seeds"));  // none diverged

    for (const std::string seeds : {"1000000..1000002", "1000002..1000002", "999999..1000000"}) {
        INFO(seeds);
        CHECK(evaluate(seeds, "no") == 2);
        CHECK(h.err.str().find("test seeds") != std::string::npos);
    }
    CHECK(h.run({"--mode", "evaluate", "--plumbing", "--config", h.config_path(), "--mixes",
                 h.path("synthetic.json"), "--seeds", "1000000..1000001", "--out",
                 h.path("no")}) == 2);
    CHECK(h.err.str().find("test seeds") != std::string::npos);
    CHECK(h.run({"--mode", "deviations", "--source", "frozen", "--config", h.config_path(),
                 "--mixes", h.path("real.json"), "--seeds", "1000000..1000001",
                 "--expect-learn-hash", hash, "--out", h.path("no")}) == 2);
    CHECK(h.err.str().find("test seeds") != std::string::npos);
    CHECK(h.run({"--mode", "pilot", "--config", h.config_path(), "--learning-seats", "1,3",
                 "--eta", "0", "--seeds", "1000000..1000001", "--out", h.path("no")}) == 2);
    CHECK(h.err.str().find("test seeds") != std::string::npos);
    CHECK_FALSE(fs::exists(h.dir.path() / "no"));
}

TEST_CASE("frozen deviations hold the others fixed and write every paired payoff",
          "[modes][deviations]") {
    Harness h("deviations_frozen");
    spit(h.path("mixes.json"), mixesText(h, true));
    std::vector<std::vector<Config>> batches;
    h.run_batch = [&batches](std::span<const Config> configs, unsigned threads) {
        batches.emplace_back(configs.begin(), configs.end());
        return er::runAll(configs, threads);
    };
    REQUIRE(h.run({"--mode", "deviations", "--plumbing", "--source", "frozen", "--config",
                   h.config_path(), "--mixes", h.path("mixes.json"), "--seeds", "100..102",
                   "--out", h.path("out")}) == 0);
    const auto files = snapshotDir(h.dir.path() / "out");
    REQUIRE(files.size() == 2);
    const auto lines = jsonLines(files.at("deviations.jsonl"));
    REQUIRE(lines.size() == 3);
    REQUIRE(batches.size() == 3);
    er::MixesFile mixes;
    REQUIRE(er::parseMixesFile(mixesText(h, true), mixes) == "");

    for (std::size_t s = 0; s < 3; ++s) {
        const std::uint64_t seed = 100 + s;
        const auto profile = equilibrium::drawProfile(kSeats, mixes.mixes, seed);
        const std::vector<Config>& configs = batches[s];
        REQUIRE(configs.size() == 25);
        for (std::size_t i = 0; i < 2; ++i) {
            for (std::size_t k = 0; k < 12; ++k) {
                // Only the deviating seat differs from the base profile.
                Config expected = configs[0];
                auto& dealer = std::get<equilibrium::CompetitiveDealerConfig>(
                    expected.seats[kSeats[i]]);
                dealer = equilibrium::withStrategy(dealer, equilibrium::strategyAt(k));
                CHECK(configs[1 + 12 * i + k] == expected);
            }
        }

        const Json& line = lines[s];
        CHECK(keys(line) == std::vector<std::string>{"seed", "profile", "source_episode",
                                                     "seats", "halted", "played_reproduced",
                                                     "conserved", "diverged_runs", "integrity",
                                                     "learners"});
        CHECK(line.at("diverged_runs") == 0);
        CHECK(line.at("seed") == seed);
        CHECK(line.at("profile") == Json(profile));
        CHECK(line.at("source_episode") == nullptr);
        CHECK(line.at("seats") == Json(kSeats));
        CHECK(line.at("played_reproduced") == true);
        REQUIRE(line.at("learners").size() == 2);
        for (std::size_t i = 0; i < 2; ++i) {
            const Json& learner = line.at("learners")[i];
            CHECK(keys(learner) == std::vector<std::string>{"seat", "edge", "pnl_fund",
                                                            "edge_eta_b", "pnl_fund_eta_b"});
            for (const std::size_t k : {std::size_t{0}, profile[i], std::size_t{11}}) {
                const RunOutcome run = equilibrium::runSummaries(configs[1 + 12 * i + k]);
                const auto& seat = run.summaries[kSeats[i] + 1];
                CHECK(learner.at("edge")[k] ==
                      equilibrium::payoff(seat, PayoffEstimator::Edge, 0.0));
                CHECK(learner.at("pnl_fund")[k] ==
                      equilibrium::payoff(seat, PayoffEstimator::PnlFund, 0.0));
                CHECK(learner.at("edge_eta_b")[k] ==
                      equilibrium::payoff(seat, PayoffEstimator::Edge, er::kEtaB));
                CHECK(learner.at("pnl_fund_eta_b")[k] ==
                      equilibrium::payoff(seat, PayoffEstimator::PnlFund, er::kEtaB));
            }
        }
    }
    h.run_batch = {};
    REQUIRE(h.run({"--mode", "deviations", "--plumbing", "--source", "frozen", "--config",
                   h.config_path(), "--mixes", h.path("mixes.json"), "--seeds", "100..102",
                   "--threads", "4", "--out", h.path("four")}) == 0);
    CHECK(snapshotDir(h.dir.path() / "four") == files);

    const Json meta = Json::parse(files.at("run_meta.json"));
    CHECK(meta.at("mode") == "deviations");
    CHECK(meta.at("source") == "frozen");
    CHECK(meta.at("eta") == 0.0);
    CHECK(meta.at("eta_b") == 63.4);
    CHECK(meta.at("input_hash") == er::hex16(er::fnv1a64(mixesText(h, true))));
    CHECK(meta.at("counts").at("reproduce_failures") == 0);
    CHECK(meta.at("counts").at("halted") == 0);
    CHECK(meta.at("counts").at("diverged_runs") == 0);
}

TEST_CASE("joint deviations sample whole played profiles of non-voided episodes",
          "[modes][deviations]") {
    Harness h("deviations_joint");
    spit(h.path("episodes.jsonl"), episodesText(h, true));
    // Two steps per run are enough here: the subject is the sampling.
    h.run_batch = [](std::span<const Config> configs, unsigned threads) {
        std::vector<Config> shortened(configs.begin(), configs.end());
        for (Config& config : shortened) {
            config.run.steps = 2;
        }
        return er::runAll(shortened, threads);
    };
    REQUIRE(h.run({"--mode", "deviations", "--plumbing", "--source", "joint", "--config",
                   h.config_path(), "--episodes-file", h.path("episodes.jsonl"), "--seeds",
                   "1950..1999", "--out", h.path("out")}) == 0);
    const auto lines = jsonLines(slurp(h.dir.path() / "out" / "deviations.jsonl"));
    REQUIRE(lines.size() == 50);
    int zeros = 0;
    int ones = 0;
    for (const Json& line : lines) {
        const auto seed = line.at("seed").get<std::uint64_t>();
        const std::size_t drawn =
            equilibrium::Rng::forStream(seed, equilibrium::Stream::JointSample, 0).uniformInt(2);
        CHECK(line.at("source_episode") == (drawn == 0 ? 0 : 2));
        const Json expected = drawn == 0 ? Json{0, 0} : Json{1, 1};
        CHECK(line.at("profile") == expected);
        zeros += drawn == 0 ? 1 : 0;
        ones += drawn == 1 ? 1 : 0;
    }
    CHECK(zeros > 0);
    CHECK(ones > 0);
    const Json meta = Json::parse(slurp(h.dir.path() / "out" / "run_meta.json"));
    CHECK(meta.at("source") == "joint");
}

TEST_CASE("deviations counts reproduce failures and halted seeds", "[modes][deviations]") {
    Harness h("deviations_counts");
    spit(h.path("mixes.json"), mixesText(h, true));
    const auto deviations = [&h](const std::string& out) {
        return h.run({"--mode", "deviations", "--plumbing", "--source", "frozen", "--config",
                      h.config_path(), "--mixes", h.path("mixes.json"), "--seeds", "100..101",
                      "--out", h.path(out)});
    };
    h.run_batch = [](std::span<const Config> configs, unsigned threads) {
        auto runs = er::runAll(configs, threads);
        ++runs.front().stats.orders_submitted;
        return runs;
    };
    CHECK(deviations("reproduce") == 2);
    CHECK(Json::parse(slurp(h.dir.path() / "reproduce" / "run_meta.json"))
              .at("counts")
              .at("reproduce_failures") == 4);  // learners x seeds

    h.run_batch = [](std::span<const Config> configs, unsigned threads) {
        auto runs = er::runAll(configs, threads);
        for (RunOutcome& run : runs) {
            run.status = EngineStatus::LedgerOverflow;
        }
        return runs;
    };
    CHECK(deviations("halted") == 3);
    const auto lines = jsonLines(slurp(h.dir.path() / "halted" / "deviations.jsonl"));
    REQUIRE(lines.size() == 2);
    CHECK(lines[0].at("halted") == true);
    CHECK(lines[0].at("learners") == nullptr);  // no payoff of a halted seed
}

// --- evaluate --swap (ADR-012 Decision 4) ---------------------------------------------------

namespace {

int evaluateSwap(Harness& h, const std::string& out, const std::string& seeds,
                 const std::vector<std::string>& extra = {}) {
    std::vector<std::string> args{"--mode",    "evaluate",      "--plumbing",
                                  "--config",  h.config_path(), "--mixes",
                                  h.path("mixes.json"), "--seeds", seeds,
                                  "--out",     h.path(out)};
    args.insert(args.end(), extra.begin(), extra.end());
    return h.run(args);
}

// The small config with a quote size per dealer that no fixed maker has by default.
Config swapBase() {
    Config config = equilibrium::learn_test::base();
    std::get<equilibrium::CompetitiveDealerConfig>(config.seats[1]).quote_qty = 17;
    std::get<equilibrium::CompetitiveDealerConfig>(config.seats[3]).quote_qty = 13;
    return config;
}

const std::string kQuotesHeader = "step,agent,bid,ask,inventory_before_act\n";

}  // namespace

TEST_CASE("evaluate --swap seats a fixed maker on one learning seat and leaves the rest as drawn",
          "[modes][evaluate][swap]") {
    Harness h("swap_pairing", swapBase());
    spit(h.path("mixes.json"), mixesText(h, true));
    er::MixesFile mixes;
    REQUIRE(er::parseMixesFile(mixesText(h, true), mixes) == "");
    REQUIRE(evaluateSwap(h, "plain", "100..107") == 0);
    const auto plain = snapshotDir(h.dir.path() / "plain");
    const Json plain_meta = Json::parse(plain.at("run_meta.json"));
    CHECK_FALSE(plain_meta.contains("swap"));

    struct Case {
        std::size_t seat;
        std::size_t other;
        std::int64_t half_spread;
        std::int64_t quote_qty;
    };
    for (const Case& c : {Case{1, 3, 5, 17}, Case{3, 1, 2, 13}}) {
        INFO("swapped seat " << c.seat);
        const std::string value = std::to_string(c.seat) + ":" + std::to_string(c.half_spread);
        const std::string out = "swapped" + std::to_string(c.seat);
        REQUIRE(evaluateSwap(h, out, "100..107", {"--swap", value}) == 0);
        const auto swapped = snapshotDir(h.dir.path() / out);
        REQUIRE(swapped.size() == plain.size());

        std::set<std::string> other_strategies;
        for (std::uint64_t seed = 100; seed <= 107; ++seed) {
            INFO("seed " << seed);
            const std::string dir = "seed_" + std::to_string(seed) + "/";
            const auto profile = equilibrium::drawProfile(kSeats, mixes.mixes, seed);
            Config expected =
                equilibrium::profileConfigs(h.config, kSeats, profile, seed).front();
            expected.seats[c.seat] =
                equilibrium::FixedSpreadMakerConfig{c.half_spread, c.quote_qty};
            const Json meta = Json::parse(swapped.at(dir + "run_meta.json"));
            const Json& config = meta.at("config");
            CHECK(config == Json::parse(equilibrium::io::toJson(expected)));
            const Json before = Json::parse(plain.at(dir + "run_meta.json")).at("config");
            REQUIRE(config.at("seats").size() == before.at("seats").size());
            for (std::size_t i = 0; i < before.at("seats").size(); ++i) {
                INFO("seat " << i);
                CHECK((config.at("seats")[i] == before.at("seats")[i]) == (i != c.seat));
            }
            other_strategies.insert(config.at("seats")[c.other].dump());

            // One dealer fewer: 60 rows, all of the other dealer (seat i is agent i + 1).
            REQUIRE(meta.at("dealers").size() == 1);
            const std::string& quotes = swapped.at(dir + "quotes.csv");
            REQUIRE(quotes.rfind(kQuotesHeader, 0) == 0);
            std::istringstream rows(quotes.substr(kQuotesHeader.size()));
            std::size_t n = 0;
            for (std::string row; std::getline(rows, row); ++n) {
                CHECK(row.substr(row.find(','), 3) == "," + std::to_string(c.other + 1) + ",");
            }
            CHECK(n == 60);
        }
        CHECK(other_strategies.size() > 1);  // the pairing above is not of a constant

        Json meta = Json::parse(swapped.at("run_meta.json"));
        CHECK(meta.at("swap") == Json{{"seat", c.seat},
                                      {"half_spread_ticks", c.half_spread},
                                      {"quote_qty", c.quote_qty}});
        meta.erase("swap");
        CHECK(meta == plain_meta);

        REQUIRE(evaluateSwap(h, out + "_four", "100..107", {"--swap", value, "--threads", "4"}) ==
                0);
        CHECK(snapshotDir(h.dir.path() / (out + "_four")) == swapped);
        REQUIRE(evaluateSwap(h, out + "_summary", "100..107",
                             {"--swap", value, "--log", "summary"}) == 0);
        CHECK(slurp(h.dir.path() / (out + "_summary") / "summary.csv") ==
              swapped.at("summary.csv"));
    }
}

TEST_CASE("evaluate --swap of the only dealer leaves an empty quote log",
          "[modes][evaluate][swap]") {
    Config config = equilibrium::engine_test::makeConfig(7, 60);
    equilibrium::engine_test::addFixedMaker(config, 4);
    config.seats.emplace_back(equilibrium::learn_test::dealer());
    equilibrium::engine_test::addFixedMaker(config, 6);
    Harness h("swap_only_dealer", config);
    spit(h.path("mixes.json"), mixesText(h, true, 500.0, true, {1}, {uniformMix()}));
    REQUIRE(evaluateSwap(h, "out", "100..101", {"--swap", "1:3"}) == 0);
    INFO(h.err.str());
    const auto files = snapshotDir(h.dir.path() / "out");
    for (std::uint64_t seed = 100; seed <= 101; ++seed) {
        const std::string dir = "seed_" + std::to_string(seed) + "/";
        CHECK(files.at(dir + "quotes.csv") == kQuotesHeader);
        const Json meta = Json::parse(files.at(dir + "run_meta.json"));
        CHECK_FALSE(meta.contains("dealers"));
        Config expected = config;
        expected.run.seed = seed;
        expected.seats[1] = equilibrium::FixedSpreadMakerConfig{3, 10};
        CHECK(meta.at("config") == Json::parse(equilibrium::io::toJson(expected)));
    }
    CHECK(files.at("summary.csv").find("\n101,2,") != std::string::npos);
}

TEST_CASE("evaluate --swap refuses a seat or a half-spread that does not fit",
          "[modes][evaluate][swap]") {
    Harness h("swap_refusals");
    spit(h.path("mixes.json"), mixesText(h, true));
    const auto refused = [&h](const std::string& value, const std::string& message) {
        const int code = evaluateSwap(h, "out", "100..101", {"--swap", value});
        INFO(value << ": " << h.err.str());
        CHECK(code == 2);
        CHECK(h.err.str().find(message) != std::string::npos);
        CHECK_FALSE(fs::exists(h.dir.path() / "out"));
    };
    // Seats 0 and 2 hold fixed makers; there is no seat 4.
    for (const char* value : {"0:2", "2:2", "4:2", "99:2"}) {
        refused(value, "learning seat");
    }
    for (const char* value : {"1:0", "1:10001", "3:9223372036854775807"}) {
        refused(value, "half_spread_ticks");
    }
    // Both ends of the range of validate() are accepted.
    for (const std::string value : {"1:1", "1:10000"}) {
        INFO(value);
        CHECK(evaluateSwap(h, "ok" + value.substr(2), "100..100",
                           {"--swap", value, "--log", "summary"}) == 0);
    }
}

// --- divergence (ADR-011 s3) ---------------------------------------------------------------

namespace {

namespace dt = equilibrium::diverge_test;

const std::vector<std::size_t> kFixtureSeats{dt::kDealerSeat};

// The diverging fixture as base config, with a manifest that allows its seeds.
struct Diverging : Harness {
    explicit Diverging(const std::string& name) : Harness(name, dt::base()) {
        const auto parsed = er::parseSeedManifest(R"({
            "reserved": [[50000, 50999], [51000, 59999]], "test_from": 1000000,
            "modes": {"learn": [[60000, 99999]], "plumbing": [[1600, 1619]],
                      "pilot": [[1600, 1619]], "shadow": [], "evaluate": [[1600, 1619]],
                      "deviations": [[1600, 1619]]}})");
        REQUIRE(parsed.error == "");
        manifest = *parsed.manifest;
        // All weight on strategy 7, which diverges on dt::kSeed.
        std::vector<double> mix(12, 0.0);
        mix[7] = 1.0;
        spit(path("mixes.json"), mixesText(*this, true, 500.0, true, kFixtureSeats, {mix}));
    }

    er::LearnRun learnFrom(std::uint64_t first_seed, const std::string& name,
                           bool plumbing = false) {
        LearnConfig learn = learnConfig(first_seed);
        learn.learning_seats = kFixtureSeats;
        return er::LearnRun{config, learn, 3, plumbing, path(name), 1};
    }

    int pilot(const std::string& seeds, const std::string& name) {
        return run({"--mode", "pilot", "--config", config_path(), "--learning-seats", "4",
                    "--eta", "0", "--seeds", seeds, "--out", path(name)});
    }

    int deviations(const std::string& seeds, const std::string& name) {
        return run({"--mode", "deviations", "--plumbing", "--source", "frozen", "--config",
                    config_path(), "--mixes", path("mixes.json"), "--seeds", seeds, "--out",
                    path(name)});
    }
};

// The number of diverged runs among the 13 of `profile` on `seed`, from the core alone.
int divergedRuns(const Config& base, const std::vector<std::size_t>& profile,
                 std::uint64_t seed) {
    int count = 0;
    for (const Config& c : equilibrium::profileConfigs(base, kFixtureSeats, profile, seed)) {
        count += equilibrium::diverged(equilibrium::runSummaries(c)) ? 1 : 0;
    }
    return count;
}

// run_batch that also breaks the reproduce check, halts every run, or both.
auto tampered(bool not_reproduced, bool halted) {
    return [not_reproduced, halted](std::span<const Config> configs, unsigned threads) {
        auto runs = er::runAll(configs, threads);
        if (not_reproduced) {
            ++runs.front().stats.orders_submitted;
        }
        if (halted) {
            for (RunOutcome& run : runs) {
                run.status = EngineStatus::LedgerOverflow;
            }
        }
        return runs;
    };
}

// The stop message: the episode or seed, the run's index, the gap and the violations.
void checkStopMessage(const std::string& message, const std::string& what) {
    INFO(message);
    for (const std::string& part :
         {what, std::string("diverged"), std::string("run "), std::string("gap"),
          std::string("violations")}) {
        CHECK(message.find(part) != std::string::npos);
    }
}

}  // namespace

TEST_CASE("a learn run stops at the first episode with a diverged run", "[modes][divergence]") {
    Diverging h("diverge_learn");
    int calls = 0;
    h.run_batch = [&calls](std::span<const Config> configs, unsigned threads) {
        ++calls;
        return er::runAll(configs, threads);
    };
    CHECK(er::learnRun(h.learnFrom(dt::kQuietSeed, "out"), h.context()) == 4);
    CHECK(calls == 2);  // the third episode is never run
    checkStopMessage(h.err.str(), "episode 1 (seed 1611)");

    const auto files = snapshotDir(h.dir.path() / "out");
    REQUIRE(files.size() == 4);
    const Json clip = Json::parse(files.at("clip.json"));
    CHECK(clip.at("diverged_runs").get<int>() >= 2);  // strategies 7 and 10
    CHECK(clip.at("episodes_run") == 1);
    CHECK(clip.at("evaluations") == 12);  // episode 0 only
    CHECK(clip.at("voided_episodes") == 0);
    CHECK(clip.at("reproduce_failures") == 0);
    CHECK(Json::parse(files.at("final.json")).at("complete") == false);
    const auto lines = jsonLines(files.at("episodes.jsonl"));
    REQUIRE(lines.size() == 2);  // the header and episode 0
    CHECK(lines[1].at("seed") == dt::kQuietSeed);
    er::EpisodesFile episodes;
    CHECK(er::parseEpisodesFile(files.at("episodes.jsonl"), episodes).find("incomplete") !=
          std::string::npos);

    // Plumbing too.
    CHECK(er::learnRun(h.learnFrom(dt::kSeed, "plumbing", true), h.context()) == 4);
    const Json plumbing = Json::parse(slurp(h.dir.path() / "plumbing" / "plumbing.json"));
    CHECK(plumbing.at("diverged_runs").get<int>() >= 2);
    CHECK(plumbing.at("episodes_run") == 0);
    CHECK(plumbing.at("complete") == false);
    checkStopMessage(h.err.str(), "episode 0 (seed 1611)");
}

TEST_CASE("learn exit codes: a reproduce failure, then divergence, then a halt",
          "[modes][divergence]") {
    Diverging h("diverge_learn_precedence");
    h.run_batch = tampered(true, false);
    CHECK(er::learnRun(h.learnFrom(dt::kSeed, "reproduce"), h.context()) == 2);
    CHECK(Json::parse(slurp(h.dir.path() / "reproduce" / "clip.json"))
              .at("diverged_runs")
              .get<int>() >= 2);

    h.run_batch = tampered(false, true);
    CHECK(er::learnRun(h.learnFrom(dt::kSeed, "halted"), h.context()) == 4);
    const Json clip = Json::parse(slurp(h.dir.path() / "halted" / "clip.json"));
    CHECK(clip.at("voided_episodes") == 0);  // apply does nothing at all
    CHECK(clip.at("episodes_run") == 0);
}

TEST_CASE("a pilot stops at the first seed with a diverged run and writes no pilot.json",
          "[modes][divergence]") {
    Diverging h("diverge_pilot");
    int calls = 0;
    h.run_batch = [&calls](std::span<const Config> configs, unsigned threads) {
        ++calls;
        return er::runAll(configs, threads);
    };
    CHECK(h.pilot("1610..1612", "out") == 4);
    CHECK(calls == 2);  // seed 1612 is never run
    checkStopMessage(h.err.str(), "seed 1611");

    const auto files = snapshotDir(h.dir.path() / "out");
    REQUIRE(files.size() == 1);
    const Json meta = Json::parse(files.at("run_meta.json"));
    CHECK(meta.at("complete") == false);
    const std::vector<std::vector<double>> uniform{uniformMix()};
    const auto profile = equilibrium::drawProfile(kFixtureSeats, uniform, dt::kSeed);
    CHECK(meta.at("counts").at("diverged_runs") == divergedRuns(h.config, profile, dt::kSeed));
    CHECK(meta.at("counts").at("halted") == 0);
    CHECK(meta.at("counts").at("reproduce_failures") == 0);

    h.run_batch = tampered(true, false);
    CHECK(h.pilot("1611..1612", "reproduce") == 2);
    h.run_batch = tampered(false, true);
    CHECK(h.pilot("1611..1612", "halted") == 4);
    CHECK_FALSE(fs::exists(h.dir.path() / "halted" / "pilot.json"));
}

TEST_CASE("deviations finish with diverged runs, count them and exit 4", "[modes][divergence]") {
    Diverging h("diverge_deviations");
    CHECK(h.deviations("1610..1612", "out") == 4);
    const auto lines = jsonLines(slurp(h.dir.path() / "out" / "deviations.jsonl"));
    REQUIRE(lines.size() == 3);  // it finishes
    const int expected = divergedRuns(h.config, {7}, dt::kSeed);
    CHECK(expected == 3);  // the played run, its repeat and strategy 10
    CHECK(lines[0].at("diverged_runs") == 0);
    CHECK(lines[1].at("diverged_runs") == expected);
    const int third = divergedRuns(h.config, {7}, 1'612);
    CHECK(lines[2].at("diverged_runs") == third);
    CHECK(Json::parse(slurp(h.dir.path() / "out" / "run_meta.json"))
              .at("counts")
              .at("diverged_runs") == expected + third);

    h.run_batch = tampered(true, false);
    CHECK(h.deviations("1611..1611", "reproduce") == 2);
    h.run_batch = tampered(false, true);
    CHECK(h.deviations("1611..1611", "halted") == 4);
}

TEST_CASE("evaluate finishes with a diverged seed, counts it and exits 4",
          "[modes][divergence]") {
    Diverging h("diverge_evaluate");
    for (const std::string log : {"full", "summary"}) {
        INFO(log);
        CHECK(h.run({"--mode", "evaluate", "--plumbing", "--config", h.config_path(), "--mixes",
                     h.path("mixes.json"), "--seeds", "1610..1612", "--log", log, "--out",
                     h.path(log)}) == 4);
        const auto files = snapshotDir(h.dir.path() / log);
        CHECK(files.contains("summary.csv"));
        CHECK(files.contains("seed_1612/run_meta.json"));  // it finishes
        const int expected =
            1 + (equilibrium::diverged(equilibrium::runSummaries(dt::base(1'612))) ? 1 : 0);
        CHECK(Json::parse(files.at("run_meta.json")).at("diverged_runs") == expected);
    }
    CHECK(h.run({"--mode", "evaluate", "--plumbing", "--config", h.config_path(), "--mixes",
                 h.path("mixes.json"), "--seeds", "1610..1610", "--out", h.path("quiet")}) == 0);
    CHECK(Json::parse(slurp(h.dir.path() / "quiet" / "run_meta.json")).at("diverged_runs") == 0);
}

// The plan labels a headline with its diverged runs and shows it without them, and summary logs
// do not say which seeds those are.
TEST_CASE("evaluate names the diverged seeds of a test run", "[modes][divergence]") {
    Diverging h("diverge_test_seeds");
    const auto parsed = er::parseSeedManifest(R"({
        "reserved": [], "test_from": 1610, "test_interval": [1610, 1612],
        "modes": {"learn": [], "plumbing": [], "pilot": [], "shadow": [], "evaluate": [],
                  "deviations": []}})");
    REQUIRE(parsed.error == "");
    h.manifest = *parsed.manifest;
    std::vector<double> mix(12, 0.0);
    mix[7] = 1.0;
    spit(h.path("real.json"), mixesText(h, false, 500.0, true, kFixtureSeats, {mix}));
    CHECK(h.run({"--mode", "evaluate", "--config", h.config_path(), "--mixes",
                 h.path("real.json"), "--seeds", "1610..1612", "--log", "summary",
                 "--expect-learn-hash", learnHash(learnConfig()), "--out", h.path("out")}) == 4);
    std::vector<std::uint64_t> expected{dt::kSeed};
    if (equilibrium::diverged(equilibrium::runSummaries(dt::base(1'612)))) {
        expected.push_back(1612);
    }
    const Json meta = Json::parse(slurp(h.dir.path() / "out" / "run_meta.json"));
    CHECK(meta.at("diverged_seeds") == Json(expected));
}
