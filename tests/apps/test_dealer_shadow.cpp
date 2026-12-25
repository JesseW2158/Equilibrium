// dealer_tools shadow (ADR-010 s4, "Distinctness of the 4c grid").
#include <catch2/catch_test_macros.hpp>

#include <nlohmann/json.hpp>

#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <sstream>
#include <string>
#include <string_view>
#include <vector>

#include "equilibrium/config.hpp"
#include "equilibrium/engine.hpp"
#include "equilibrium/run_summary.hpp"
#include "equilibrium_io/config_json.hpp"
#include "measure.hpp"
#include "output.hpp"
#include "shadow.hpp"

namespace fs = std::filesystem;
namespace dt = equilibrium::dealer_tools;
namespace er = equilibrium::runner;
using equilibrium::CompetitiveDealerConfig;
using equilibrium::Config;
using equilibrium::Placement;
using equilibrium::QuoteInputs;

namespace {

class TempDir {
public:
    explicit TempDir(const std::string& name)
        : path_(fs::temp_directory_path() / ("eq_shadow_" + name)) {
        std::error_code ec;
        fs::remove_all(path_, ec);
        fs::create_directories(path_);
    }
    ~TempDir() {
        std::error_code ec;
        fs::remove_all(path_, ec);
    }
    TempDir(const TempDir&) = delete;
    TempDir& operator=(const TempDir&) = delete;
    [[nodiscard]] const fs::path& path() const { return path_; }

private:
    fs::path path_;
};

std::string readFile(const fs::path& path) {
    std::ifstream in(path, std::ios::binary);
    return {std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>()};
}

void writeFile(const fs::path& path, const std::string& text) {
    std::ofstream out(path, std::ios::binary | std::ios::trunc);
    out << text;
}

const char* const kDealerJson = R"({"quote_qty":10,"gamma":0.05,"beta_ticks":0.5,
    "horizon_steps":10,"ofi_window_steps":10,"sigma_prior_ticks":2.0,
    "sigma_half_life_steps":100,"a_prior_ticks":0.5,"a_volume_memory_shares":1000})";

CompetitiveDealerConfig dealerParams() {
    CompetitiveDealerConfig d;
    const std::string error = dt::parseDealerParams(kDealerJson, d);
    REQUIRE(error.empty());
    return d;
}

Config loadRepoConfig(const std::string& relative) {
    const auto parsed = equilibrium::io::parseConfig(
        readFile(fs::path(EQUILIBRIUM_REPO_CONFIGS_DIR) / relative));
    REQUIRE(parsed.config.has_value());
    return *parsed.config;
}

constexpr std::size_t kFocal = 4;  // the fixed_spread_maker at 10 in TC_10

// The four output files of a run, as text. `shadow` wraps the focal seat.
struct Files {
    std::string market, agents, trades, summary;
    dt::ShadowSeedResult shadow;
};

Files runFiles(const Config& config, bool shadow) {
    std::ostringstream market, agents, trades, parents, summary_text;
    er::CsvFullSink csv(market, agents, trades, parents);
    equilibrium::SummaryAccumulator summary;
    er::FanOutSink sink({&csv, &summary});
    Files files;
    equilibrium::EngineStatus status = equilibrium::EngineStatus::Running;
    if (shadow) {
        files.shadow = dt::runShadowSeed(config, dealerParams(), kFocal, &sink);
        status = files.shadow.status;
    } else {
        equilibrium::SimulationEngine engine(config, &sink);
        status = engine.run(config.run.steps);
    }
    er::writeSummaryHeader(summary_text);
    REQUIRE(er::writeSummaryRows(summary_text, config.run.seed, summary, status));
    files.market = market.str();
    files.agents = agents.str();
    files.trades = trades.str();
    files.summary = summary_text.str();
    return files;
}

struct Outcome {
    int code = 0;
    std::string out;
    std::string err;
};

Outcome shadowCli(const std::vector<std::string>& storage) {
    std::vector<std::string_view> args(storage.begin(), storage.end());
    std::ostringstream out;
    std::ostringstream err;
    Outcome o;
    o.code = dt::run(args, out, err);
    o.out = out.str();
    o.err = err.str();
    return o;
}

}  // namespace

TEST_CASE("shadow: the 24 strategies are in the stated order", "[dealer_shadow]") {
    const auto& s = dt::shadowStrategies();
    REQUIRE(s.size() == 24);
    const Placement placements[] = {Placement::Improve, Placement::Join, Placement::Behind};
    const int skews[] = {1, 4};
    const int floors[] = {1, 2, 4, 8};
    std::size_t k = 0;
    for (const Placement p : placements) {
        for (const int skew : skews) {
            for (const int floor_mult : floors) {
                CHECK(s[k].placement == p);
                CHECK(s[k].s == skew);
                CHECK(s[k].f == floor_mult);
                ++k;
            }
        }
    }
}

TEST_CASE("shadow: floors 0 and 1 give the ADR-011 index k = 4p + 2si + fi", "[dealer_shadow]") {
    const std::vector<int> floors{0, 1};
    const auto s = dt::shadowStrategies(floors);
    REQUIRE(s.size() == 12);
    const Placement placements[] = {Placement::Improve, Placement::Join, Placement::Behind};
    for (std::size_t p = 0; p < 3; ++p) {
        for (std::size_t si = 0; si < 2; ++si) {
            for (std::size_t fi = 0; fi < 2; ++fi) {
                const std::size_t k = 4 * p + 2 * si + fi;
                CHECK(s[k].placement == placements[p]);
                CHECK(s[k].s == (si == 0 ? 1 : 4));
                CHECK(s[k].f == floors[fi]);
            }
        }
    }
    // 66 pairs in lexicographic order.
    std::size_t expected = 0;
    for (std::size_t i = 0; i < 12; ++i) {
        for (std::size_t j = i + 1; j < 12; ++j) {
            CHECK(dt::shadowPairIndex(i, j, 12) == expected);
            ++expected;
        }
    }
    CHECK(expected == 66);

    // With a = 20 the floor terms are 105 -+ 20 f: f = 0 and f = 1 quote differently.
    CompetitiveDealerConfig d = dealerParams();
    dt::ShadowEvaluator ev(d, 10000.0, floors);
    QuoteInputs in;
    in.rival_bid = 100;
    in.rival_ask = 110;
    in.m0_fallback = 105.0;
    in.a = 20.0;
    ev.accumulate(in);
    CHECK(ev.strategies().size() == 12);
    for (std::size_t qi = 0; qi < dt::kShadowQCount; ++qi) {
        REQUIRE(ev.differ()[qi].size() == 66);
        CHECK(ev.differ()[qi][dt::shadowPairIndex(0, 1, 12)] == 1);
    }
}

TEST_CASE("shadow: the 276 pairs are numbered in lexicographic order of (i, j)",
          "[dealer_shadow]") {
    CHECK(dt::shadowPairIndex(0, 1, 24) == 0);
    CHECK(dt::shadowPairIndex(0, 2, 24) == 1);
    CHECK(dt::shadowPairIndex(0, 23, 24) == 22);
    CHECK(dt::shadowPairIndex(1, 2, 24) == 23);
    CHECK(dt::shadowPairIndex(22, 23, 24) == 275);
    std::size_t expected = 0;
    for (std::size_t i = 0; i < 24; ++i) {
        for (std::size_t j = i + 1; j < 24; ++j) {
            CHECK(dt::shadowPairIndex(i, j, 24) == expected);
            ++expected;
        }
    }
    CHECK(expected == 276);
}

TEST_CASE("shadow: a hand-checked act, strategies that differ only in f", "[dealer_shadow]") {
    // Rivals 100 / 110, ofi 0, sigma 0 (so kappa = 0), a = 0 (so w = 0.5 for every f):
    // r = 105, floor terms bid 104 and ask 106 (never binding). Placement terms:
    //   improve 101 / 109, join 100 / 110, behind 99 / 111.
    // So only placement distinguishes quotes; s (sigma = 0) and f (a = 0) do not.
    CompetitiveDealerConfig d = dealerParams();
    d.gamma = 0.5;
    dt::ShadowEvaluator ev(d, 10000.0);
    QuoteInputs in;
    in.rival_bid = 100;
    in.rival_ask = 110;
    in.m0_fallback = 105.0;
    ev.accumulate(in);
    CHECK(ev.acts() == 1);
    std::int64_t differing = 0;
    for (std::size_t qi = 0; qi < dt::kShadowQCount; ++qi) {
        for (std::size_t i = 0; i < 24; ++i) {
            for (std::size_t j = i + 1; j < 24; ++j) {
                const bool same_placement =
                    dt::shadowStrategies()[i].placement == dt::shadowStrategies()[j].placement;
                const std::int64_t count = ev.differ()[qi][dt::shadowPairIndex(i, j, 24)];
                if (same_placement) {
                    CHECK(count == 0);  // includes every pair that differs only in f
                } else {
                    CHECK(count == 1);
                }
                differing += count;
            }
        }
    }
    CHECK(differing == 3 * 192);  // 276 - 3 * C(8, 2) pairs differ in placement

    // The same act with a floor that binds (a = 20: floor terms 105 -+ 20 f) separates the
    // pair (improve s1 f1, improve s1 f2) at every q.
    QuoteInputs binding = in;
    binding.a = 20.0;
    ev.accumulate(binding);
    CHECK(ev.acts() == 2);
    for (std::size_t qi = 0; qi < dt::kShadowQCount; ++qi) {
        CHECK(ev.differ()[qi][dt::shadowPairIndex(0, 1, 24)] == 1);
    }
}

TEST_CASE("shadow: a decorated run is byte-identical to the plain run", "[dealer_shadow]") {
    for (const std::uint64_t seed : {1U, 2U}) {
        Config config = loadRepoConfig("phase4a/TC_10.json");
        config.run.seed = seed;
        config.run.steps = 2000;
        REQUIRE(equilibrium::validate(config).empty());
        const Files plain = runFiles(config, false);
        const Files decorated = runFiles(config, true);
        CHECK(!plain.market.empty());
        CHECK(plain.market == decorated.market);
        CHECK(plain.trades == decorated.trades);
        CHECK(plain.agents == decorated.agents);
        CHECK(plain.summary == decorated.summary);
        CHECK(decorated.shadow.acts == 2000);
        CHECK(decorated.shadow.estimators_consistent);
    }
}

TEST_CASE("shadow: pairs that differ in placement differ on most acts", "[dealer_shadow]") {
    Config config = loadRepoConfig("phase4a/TC_10.json");
    config.run.seed = 1;
    config.run.steps = 2000;
    const dt::ShadowSeedResult r = dt::runShadowSeed(config, dealerParams(), kFocal);
    REQUIRE(r.acts == 2000);
    const auto& s = dt::shadowStrategies();
    for (std::size_t qi = 0; qi < dt::kShadowQCount; ++qi) {
        for (std::size_t i = 0; i < 24; ++i) {
            for (std::size_t j = i + 1; j < 24; ++j) {
                const std::int64_t count = r.differ[qi][dt::shadowPairIndex(i, j, 24)];
                CHECK(count >= 0);
                CHECK(count <= r.acts);
                // Threshold stated in advance: at f = 1 (the floor rarely binds) a placement
                // pair differs on more than half the acts. At larger f the floor binds
                // often and placement is mostly inert; that is a finding, not a test.
                if (s[i].placement != s[j].placement && s[i].s == s[j].s && s[i].f == 1 &&
                    s[j].f == 1) {
                    CHECK(count > r.acts / 2);
                }
            }
        }
    }
}

TEST_CASE("shadow: the CLI writes one line per seed with the stated shape", "[dealer_shadow]") {
    TempDir dir("cli");
    const Config config = loadRepoConfig("phase4a/TC_10.json");
    writeFile(dir.path() / "config.json", equilibrium::io::toJson(config));
    writeFile(dir.path() / "dealer.json", kDealerJson);
    const std::string out_path = (dir.path() / "shadow.jsonl").string();
    const Outcome o = shadowCli({"shadow", "--config", (dir.path() / "config.json").string(),
                                 "--dealer-params", (dir.path() / "dealer.json").string(),
                                 "--seeds", "1900..1901", "--steps", "300", "--out", out_path,
                                 "--focal-seat", "4"});
    REQUIRE(o.code == 0);
    std::istringstream lines(readFile(out_path));
    std::string line;
    std::vector<std::uint64_t> seeds;
    while (std::getline(lines, line)) {
        const auto j = nlohmann::json::parse(line);
        seeds.push_back(j.at("seed").get<std::uint64_t>());
        CHECK(j.at("config_hash").get<std::string>().size() == 16);
        CHECK(j.at("steps").get<std::int64_t>() == 300);
        CHECK(j.at("acts").get<std::int64_t>() == 300);
        CHECK(j.at("strategies").size() == 24);
        CHECK(j.at("strategies")[0].at("placement").get<std::string>() == "improve");
        CHECK(j.at("strategies")[23].at("placement").get<std::string>() == "behind");
        CHECK(j.at("strategies")[23].at("s").get<int>() == 4);
        CHECK(j.at("strategies")[23].at("f").get<int>() == 8);
        CHECK(j.at("q_lots") == nlohmann::json::array({-5, 0, 5}));
        REQUIRE(j.at("differ").size() == 3);
        for (const auto& row : j.at("differ")) {
            CHECK(row.size() == 276);
        }
        CHECK(j.at("estimators_consistent").get<bool>());
    }
    CHECK(seeds == std::vector<std::uint64_t>{1900, 1901});
}

TEST_CASE("shadow: refusals give exit code 2 and write nothing", "[dealer_shadow]") {
    TempDir dir("refuse");
    const Config config = loadRepoConfig("phase4a/TC_10.json");
    const std::string config_path = (dir.path() / "config.json").string();
    const std::string dealer_path = (dir.path() / "dealer.json").string();
    const std::string out_path = (dir.path() / "shadow.jsonl").string();
    writeFile(config_path, equilibrium::io::toJson(config));
    writeFile(dealer_path, kDealerJson);
    const auto cli = [&](const std::string& config_file, const std::string& seeds,
                         const std::string& focal) {
        return shadowCli({"shadow", "--config", config_file, "--dealer-params", dealer_path,
                          "--seeds", seeds, "--steps", "100", "--out", out_path, "--focal-seat",
                          focal});
    };

    SECTION("a bad seed") {
        for (const char* seeds : {"1..2", "1199..1200", "1299..1300", "1000..1000",
                                  "1900..2000", "50000..50000", "1000000..1000000",
                                  "1299..1400", "1399..1400", "1499..1500", "1899..1900",
                                  "1949..1950", "1950..1950", "1999..1999", "51200..51200"}) {
            CAPTURE(seeds);
            CHECK(cli(config_path, seeds, "4").code == 2);
        }
        CHECK(!fs::exists(out_path));
    }
    SECTION("a config with a competitive_dealer seat") {
        Config with_dealer = config;
        with_dealer.seats.emplace_back(CompetitiveDealerConfig{});
        const std::string path = (dir.path() / "dealer_config.json").string();
        writeFile(path, equilibrium::io::toJson(with_dealer));
        const Outcome o = cli(path, "1900..1900", "4");
        CHECK(o.code == 2);
        CHECK(o.err.find("competitive_dealer") != std::string::npos);
        CHECK(!fs::exists(out_path));
    }
    SECTION("a focal seat that is not a fixed_spread_maker, or out of range") {
        CHECK(cli(config_path, "1900..1900", "0").code == 2);
        CHECK(cli(config_path, "1900..1900", "99").code == 2);
        CHECK(!fs::exists(out_path));
    }
    SECTION("bad dealer params") {
        std::string negative = kDealerJson;
        negative.replace(negative.find("0.05"), 4, "-1");
        writeFile(dealer_path, negative);
        const Outcome o = cli(config_path, "1900..1900", "4");
        CHECK(o.code == 2);
        CHECK(o.err.find("gamma") != std::string::npos);
        CHECK(!fs::exists(out_path));
    }
}

TEST_CASE("shadow: a valid seed range is accepted at both ends", "[dealer_shadow]") {
    TempDir dir("range");
    const Config config = loadRepoConfig("phase4a/TC_10.json");
    writeFile(dir.path() / "config.json", equilibrium::io::toJson(config));
    writeFile(dir.path() / "dealer.json", kDealerJson);
    const std::string out_path = (dir.path() / "shadow.jsonl").string();
    for (const char* seeds : {"1200..1200", "1299..1299", "1900..1900", "1949..1949"}) {
        const Outcome o = shadowCli({"shadow", "--config", (dir.path() / "config.json").string(),
                                     "--dealer-params", (dir.path() / "dealer.json").string(),
                                     "--seeds", seeds, "--steps", "20", "--out", out_path,
                                     "--focal-seat", "4"});
        CAPTURE(seeds, o.err);
        CHECK(o.code == 0);
        fs::remove(out_path);
    }
}

// The 1,400-1,499 block is the 4c distinctness experiment: no test simulates it. The seed check
// comes before any file is read, so an accepted range gets as far as the missing config.
TEST_CASE("shadow: the distinctness block is accepted without being run", "[dealer_shadow]") {
    TempDir dir("block");
    const std::string missing = (dir.path() / "no_config.json").string();
    for (const char* seeds : {"1400..1400", "1499..1499", "1400..1499"}) {
        const Outcome o = shadowCli({"shadow", "--config", missing, "--dealer-params", missing,
                                     "--seeds", seeds, "--steps", "20", "--out",
                                     (dir.path() / "shadow.jsonl").string(), "--focal-seat", "4"});
        CAPTURE(seeds, o.err);
        CHECK(o.code == 2);
        CHECK(o.err.find("cannot read") != std::string::npos);
    }
}

TEST_CASE("shadow: --floors sets the strategy set and the default is 1,2,4,8", "[dealer_shadow]") {
    TempDir dir("floors");
    const Config config = loadRepoConfig("phase4a/TC_10.json");
    writeFile(dir.path() / "config.json", equilibrium::io::toJson(config));
    writeFile(dir.path() / "dealer.json", kDealerJson);
    const auto runTo = [&](const std::string& name, const std::vector<std::string>& extra) {
        const std::string out_path = (dir.path() / name).string();
        std::vector<std::string> args{"shadow",
                                      "--config",
                                      (dir.path() / "config.json").string(),
                                      "--dealer-params",
                                      (dir.path() / "dealer.json").string(),
                                      "--seeds",
                                      "1900..1900",
                                      "--steps",
                                      "200",
                                      "--out",
                                      out_path,
                                      "--focal-seat",
                                      "4"};
        args.insert(args.end(), extra.begin(), extra.end());
        const Outcome o = shadowCli(args);
        CAPTURE(o.err);
        REQUIRE(o.code == 0);
        return readFile(out_path);
    };

    const std::string plain = runTo("default.jsonl", {});
    CHECK(!plain.empty());
    CHECK(plain == runTo("explicit.jsonl", {"--floors", "1,2,4,8"}));

    const auto j = nlohmann::json::parse(runTo("zero_one.jsonl", {"--floors", "0,1"}));
    REQUIRE(j.at("strategies").size() == 12);
    CHECK(j.at("strategies")[0].at("f").get<int>() == 0);
    CHECK(j.at("strategies")[1].at("f").get<int>() == 1);
    CHECK(j.at("strategies")[2].at("s").get<int>() == 4);
    CHECK(j.at("strategies")[4].at("placement").get<std::string>() == "join");
    REQUIRE(j.at("differ").size() == 3);
    for (const auto& row : j.at("differ")) {
        CHECK(row.size() == 66);
    }
}

TEST_CASE("shadow: a bad --floors list is refused and nothing is written", "[dealer_shadow]") {
    TempDir dir("badfloors");
    const Config config = loadRepoConfig("phase4a/TC_10.json");
    writeFile(dir.path() / "config.json", equilibrium::io::toJson(config));
    writeFile(dir.path() / "dealer.json", kDealerJson);
    const std::string out_path = (dir.path() / "shadow.jsonl").string();
    for (const char* floors : {"", ",", "0,", ",1", "0,,1", "1,0", "1,1", "-1,0", "-0", "1.5",
                               "0;1", "0, 1", "a", "0x1", "99999999999999999999"}) {
        const Outcome o = shadowCli({"shadow", "--config", (dir.path() / "config.json").string(),
                                     "--dealer-params", (dir.path() / "dealer.json").string(),
                                     "--seeds", "1900..1900", "--steps", "20", "--out", out_path,
                                     "--focal-seat", "4", "--floors", floors});
        CAPTURE(floors, o.err);
        CHECK(o.code == 2);
        CHECK(o.err.find("--floors") != std::string::npos);
    }
    CHECK(!fs::exists(out_path));
}

TEST_CASE("shadow: an existing --out is refused and left untouched", "[dealer_shadow]") {
    TempDir dir("existing");
    const Config config = loadRepoConfig("phase4a/TC_10.json");
    writeFile(dir.path() / "config.json", equilibrium::io::toJson(config));
    writeFile(dir.path() / "dealer.json", kDealerJson);
    // An earlier result, and one of the inputs named again as the output.
    writeFile(dir.path() / "earlier.jsonl", "earlier result\n");
    for (const char* name : {"earlier.jsonl", "dealer.json", "config.json"}) {
        const std::string before = readFile(dir.path() / name);
        const Outcome o = shadowCli({"shadow", "--config", (dir.path() / "config.json").string(),
                                     "--dealer-params", (dir.path() / "dealer.json").string(),
                                     "--seeds", "1900..1900", "--steps", "20", "--out",
                                     (dir.path() / name).string(), "--focal-seat", "4"});
        CAPTURE(name, o.err);
        CHECK(o.code == 2);
        CHECK(o.err.find("already exists") != std::string::npos);
        CHECK(readFile(dir.path() / name) == before);
    }
}

// A ledger overflow cannot be provoked through a config in a test-sized run, so the last step
// of the subcommand is tested on its own.
TEST_CASE("shadow: a ledger overflow writes nothing and exits 3", "[dealer_shadow]") {
    TempDir dir("overflow");
    const fs::path out_path = dir.path() / "shadow.jsonl";
    std::ostringstream err;
    CHECK(dt::writeShadowOutput(out_path.string(), "{}\n", /*overflow=*/true, err) == 3);
    CHECK(!fs::exists(out_path));
    CHECK(err.str().find("overflow") != std::string::npos);

    CHECK(dt::writeShadowOutput(out_path.string(), "{}\n", /*overflow=*/false, err) == 0);
    CHECK(readFile(out_path) == "{}\n");
}

TEST_CASE("shadow: the dealer params must give the four calibration keys", "[dealer_shadow]") {
    for (const char* key : {"gamma", "beta_ticks", "sigma_prior_ticks", "a_prior_ticks"}) {
        nlohmann::json params = nlohmann::json::parse(kDealerJson);
        params.erase(key);
        CompetitiveDealerConfig d;
        const std::string error = dt::parseDealerParams(params.dump(), d);
        CAPTURE(key, error);
        CHECK(error.find(key) != std::string::npos);
    }
    // A measured zero, given explicitly, is a value like any other.
    nlohmann::json zeros = nlohmann::json::parse(kDealerJson);
    zeros["gamma"] = 0;
    zeros["beta_ticks"] = 0;
    zeros["a_prior_ticks"] = 0;
    CompetitiveDealerConfig d;
    CHECK(dt::parseDealerParams(zeros.dump(), d).empty());
}
