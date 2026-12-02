#include <catch2/catch_approx.hpp>
#include <catch2/catch_test_macros.hpp>

#include <nlohmann/json.hpp>

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <sstream>
#include <string>
#include <string_view>
#include <vector>

#include "dealer_export.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/dealer/estimators.hpp"
#include "equilibrium/engine.hpp"
#include "equilibrium_io/config_json.hpp"
#include "measure.hpp"
#include "output.hpp"

namespace fs = std::filesystem;
namespace er = equilibrium::runner;
using Catch::Approx;
using equilibrium::AdverseSelectionEstimator;
using equilibrium::Config;
using equilibrium::EngineStatus;
using equilibrium::SimulationEngine;

namespace {

// A scratch directory removed on destruction.
class TempDir {
public:
    explicit TempDir(const std::string& name)
        : path_(fs::temp_directory_path() / ("eq_dealer_tools_" + name)) {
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

void writeFile(const fs::path& path, const std::string& text) {
    std::ofstream out(path, std::ios::binary | std::ios::trunc);
    out << text;
}

struct TapeTrade {
    std::int64_t step;
    char side;  // 'B' or 'S'
    std::int64_t qty;
};

constexpr const char* kMarketHeader =
    "step,fundamental,regime,best_bid,best_ask,mid,spread,reference_price,bid_depth,ask_depth,"
    "trades,volume,pre_arrival_ref\n";
constexpr const char* kMarketHeaderNoRef =
    "step,fundamental,regime,best_bid,best_ask,mid,spread,reference_price,bid_depth,ask_depth,"
    "trades,volume\n";

// Writes market.csv (ref[i] is the pre-arrival reference of step i + 1), trades.csv and
// run_meta.json (seed and config_hash only) into `dir`.
void writeRun(const fs::path& dir, const std::vector<double>& ref,
              const std::vector<TapeTrade>& trades, std::uint64_t seed, bool with_ref = true) {
    std::ostringstream market;
    market << (with_ref ? kMarketHeader : kMarketHeaderNoRef);
    for (std::size_t i = 0; i < ref.size(); ++i) {
        market << (i + 1) << ",100,quiet,99,101,100,2,100,0,0,0,0";
        if (with_ref) {
            market << ',' << ref[i];
        }
        market << '\n';
    }
    writeFile(dir / "market.csv", market.str());

    std::ostringstream tape;
    tape << "step,seq,price,qty,aggressor,resting_agent,incoming_agent\n";
    std::uint64_t seq = 1;
    for (const TapeTrade& t : trades) {
        tape << t.step << ',' << seq++ << ",100," << t.qty << ','
             << (t.side == 'B' ? "buy" : "sell") << ",1,0\n";
    }
    writeFile(dir / "trades.csv", tape.str());
    writeFile(dir / "run_meta.json",
              "{\"seed\": " + std::to_string(seed) + ", \"config_hash\": \"abcdef0123456789\"}\n");
}

struct Outcome {
    int code = 0;
    std::string out;
    std::string err;
};

Outcome measure(const fs::path& dir, const std::string& seed,
                std::vector<std::string> extra = {}) {
    std::vector<std::string> storage{"measure", "--run-dir", dir.string(), "--seed", seed};
    storage.insert(storage.end(), extra.begin(), extra.end());
    std::vector<std::string_view> args(storage.begin(), storage.end());
    std::ostringstream out;
    std::ostringstream err;
    Outcome outcome;
    outcome.code = equilibrium::dealer_tools::run(args, out, err);
    outcome.out = out.str();
    outcome.err = err.str();
    return outcome;
}

// The hand-made tape, T = 6, h = 2, W = 2:
//   ref:    1:100 2:101 3:103 4:102 5:106 6:105
//   trades: (1 buy 10) (2 sell 4) (4 buy 5) (4 buy 3) (4 sell 2) (6 buy 1)
const std::vector<double> kRef{100, 101, 103, 102, 106, 105};
const std::vector<TapeTrade> kTrades{{1, 'B', 10}, {2, 'S', 4}, {4, 'B', 5},
                                     {4, 'B', 3},  {4, 'S', 2}, {6, 'B', 1}};

}  // namespace

TEST_CASE("measure: OLS sums equal the hand computation (OFI excludes step t, h-delay)",
          "[dealer_tools]") {
    TempDir dir("hand");
    writeRun(dir.path(), kRef, kTrades, 7);
    const Outcome o = measure(dir.path(), "7", {"--h", "2", "--w", "2", "--burn-in-from", "2"});
    REQUIRE(o.code == 0);
    REQUIRE(o.out.back() == '\n');
    REQUIRE(std::count(o.out.begin(), o.out.end(), '\n') == 1);
    const auto j = nlohmann::json::parse(o.out);

    CHECK(j.at("seed").get<std::uint64_t>() == 7U);
    CHECK(j.at("config_hash").get<std::string>() == "abcdef0123456789");
    CHECK(j.at("steps").get<std::int64_t>() == 6);

    // t = 1..4: x = OFI(t) = 0, 1, 3/7, -1; y = ref[t+2] - ref[t] = 3, 1, 3, 3.
    const auto& ols = j.at("ols");
    CHECK(ols.at("n").get<std::int64_t>() == 4);
    CHECK(ols.at("sx").get<double>() == Approx(3.0 / 7.0).epsilon(1e-12));
    CHECK(ols.at("sy").get<double>() == 10.0);
    CHECK(ols.at("sxx").get<double>() == Approx(107.0 / 49.0).epsilon(1e-12));
    CHECK(ols.at("sxy").get<double>() == Approx(-5.0 / 7.0).epsilon(1e-12));
    CHECK(ols.at("syy").get<double>() == 28.0);

    // First differences ref[t] - ref[t-1], t = 2..6: 1, 2, -1, 4, -1.
    CHECK(j.at("sigma").at("n").get<std::int64_t>() == 5);
    CHECK(j.at("sigma").at("sum_sq").get<double>() == 23.0);

    // Observations of steps 1, 2, 4 (a step's observation needs ref[t+2], so t <= 4):
    // 1 buy 10 -> +3, 2 sell 4 -> -1, 4 buy 8 -> +3, 4 sell 2 -> -3.
    const auto& a = j.at("a");
    CHECK(a.at("obs_count").get<std::int64_t>() == 4);
    CHECK(a.at("sum_value_shares").get<double>() == 44.0);
    CHECK(a.at("sum_shares").get<double>() == 24.0);
    // burn-in from step 2: steps 2 and 4.
    CHECK(a.at("burnin_sum_value_shares").get<double>() == 14.0);
    CHECK(a.at("burnin_sum_shares").get<double>() == 14.0);
    // The dealer's timing: its last act (step 6) feeds step 5, so steps 1, 2 only resolve.
    const auto& d = j.at("a_dealer_timing");
    CHECK(d.at("obs_count").get<std::int64_t>() == 2);
    CHECK(d.at("sum_value_shares").get<double>() == 26.0);
    CHECK(d.at("sum_shares").get<double>() == 14.0);
    CHECK(d.at("burnin_sum_value_shares").get<double>() == -4.0);
    CHECK(d.at("burnin_sum_shares").get<double>() == 4.0);

    CHECK(j.at("ofi_consistent").get<bool>());
    CHECK(j.at("volatility_consistent").get<bool>());
    CHECK(j.at("adverse_selection_consistent").get<bool>());
    CHECK(j.at("h").get<std::int64_t>() == 2);
    CHECK(j.at("w").get<std::int64_t>() == 2);
}

TEST_CASE("measure: the a sums equal a direct AdverseSelectionEstimator replay",
          "[dealer_tools]") {
    // A deterministic pseudo-random tape of 400 steps.
    std::vector<double> ref;
    std::vector<TapeTrade> trades;
    std::uint64_t state = 12345;
    const auto next = [&state]() {
        state = state * 6364136223846793005ULL + 1442695040888963407ULL;
        return static_cast<std::uint32_t>(state >> 33);
    };
    double r = 1000.0;
    std::vector<double> buy(401, 0.0);
    std::vector<double> sell(401, 0.0);
    for (std::int64_t t = 1; t <= 400; ++t) {
        r += static_cast<double>(next() % 7) - 3.0;
        ref.push_back(r);
        const std::uint32_t k = next() % 4;
        for (std::uint32_t i = 0; i < k; ++i) {
            const std::int64_t qty = static_cast<std::int64_t>(next() % 9) + 1;
            const bool is_buy = next() % 2 == 0;
            trades.push_back({t, is_buy ? 'B' : 'S', qty});
            (is_buy ? buy : sell)[static_cast<std::size_t>(t)] += static_cast<double>(qty);
        }
    }
    TempDir dir("replay");
    writeRun(dir.path(), ref, trades, 9);
    const Outcome o = measure(dir.path(), "9",
                              {"--h", "5", "--burn-in-from", "100", "--volume-memory", "250"});
    REQUIRE(o.code == 0);
    const auto j = nlohmann::json::parse(o.out);

    AdverseSelectionEstimator full(5, 0.0, 250.0, 100);
    AdverseSelectionEstimator dealer(5, 0.0, 250.0, 100);
    double sum = 0.0;
    double shares = 0.0;
    std::int64_t count = 0;
    for (std::int64_t t = 1; t <= 400; ++t) {
        const auto idx = static_cast<std::size_t>(t);
        for (const auto& ob : full.feedStep(t, buy[idx], sell[idx], ref[idx - 1])) {
            sum += ob.value * ob.shares;
            shares += ob.shares;
            ++count;
        }
        if (t <= 399) {
            dealer.feedStep(t, buy[idx], sell[idx], ref[idx - 1]);
        }
    }
    const auto& a = j.at("a");
    CHECK(a.at("obs_count").get<std::int64_t>() == count);
    CHECK(a.at("sum_value_shares").get<double>() == Approx(sum).epsilon(1e-12));
    CHECK(a.at("sum_shares").get<double>() == shares);
    REQUIRE(full.burnInMean().has_value());
    CHECK(a.at("burnin_sum_shares").get<double>() == full.burnInShares());
    CHECK(a.at("burnin_sum_value_shares").get<double>() / a.at("burnin_sum_shares").get<double>() ==
          Approx(*full.burnInMean()).epsilon(1e-12));
    const auto& d = j.at("a_dealer_timing");
    REQUIRE(dealer.burnInMean().has_value());
    CHECK(d.at("burnin_sum_shares").get<double>() == dealer.burnInShares());
    CHECK(d.at("burnin_sum_value_shares").get<double>() / d.at("burnin_sum_shares").get<double>() ==
          Approx(*dealer.burnInMean()).epsilon(1e-12));
}

TEST_CASE("measure: a market.csv without pre_arrival_ref is refused with exit code 2",
          "[dealer_tools]") {
    TempDir dir("noref");
    writeRun(dir.path(), kRef, kTrades, 7, /*with_ref=*/false);
    const Outcome o = measure(dir.path(), "7", {"--h", "2"});
    CHECK(o.code == 2);
    CHECK(o.out.empty());
    CHECK(o.err.find("pre_arrival_ref") != std::string::npos);
}

TEST_CASE("measure: reserved and test seeds are refused with exit code 2", "[dealer_tools]") {
    TempDir dir("seeds");
    for (const char* seed : {"50000", "55555", "59999", "1000000", "1000001", "99999999"}) {
        writeRun(dir.path(), kRef, kTrades, std::stoull(seed));
        const Outcome o = measure(dir.path(), seed, {"--h", "2"});
        INFO("seed " << seed);
        CHECK(o.code == 2);
        CHECK(o.out.empty());
    }
    for (const char* seed : {"1", "1999", "49999", "60000", "999999"}) {
        writeRun(dir.path(), kRef, kTrades, std::stoull(seed));
        const Outcome o = measure(dir.path(), seed, {"--h", "2"});
        INFO("seed " << seed);
        CHECK(o.code == 0);
    }
}

TEST_CASE("measure: the gate accepts a matching config hash on a gate seed", "[dealer_tools]") {
    TempDir dir("gate_ok");
    for (const char* seed : {"51000", "51100", "51199"}) {
        writeRun(dir.path(), kRef, kTrades, std::stoull(seed));
        const Outcome o = measure(dir.path(), seed,
                                  {"--h", "2", "--gate", "--expect-config-hash", "abcdef0123456789"});
        INFO("seed " << seed << " err " << o.err);
        REQUIRE(o.code == 0);
        const auto j = nlohmann::json::parse(o.out);
        CHECK(j.at("seed").get<std::uint64_t>() == std::stoull(seed));
        CHECK(j.at("config_hash").get<std::string>() == "abcdef0123456789");
    }
}

TEST_CASE("measure: the gate refuses a wrong or missing hash, a bad seed, or no --gate",
          "[dealer_tools]") {
    TempDir dir("gate_refuse");
    const std::string hash = "abcdef0123456789";
    writeRun(dir.path(), kRef, kTrades, 51000);
    // wrong hash
    Outcome o = measure(dir.path(), "51000",
                        {"--h", "2", "--gate", "--expect-config-hash", "0000000000000000"});
    CHECK(o.code == 2);
    CHECK(o.out.empty());
    // missing hash
    o = measure(dir.path(), "51000", {"--h", "2", "--gate"});
    CHECK(o.code == 2);
    CHECK(o.out.empty());
    // a gate seed without --gate (also with a hash)
    o = measure(dir.path(), "51000", {"--h", "2"});
    CHECK(o.code == 2);
    CHECK(o.out.empty());
    o = measure(dir.path(), "51000", {"--h", "2", "--expect-config-hash", hash});
    CHECK(o.code == 2);
    CHECK(o.out.empty());
    // seeds outside 51000-51199 (51200-51399 was released after attempt 1 was not void), with --gate and the right hash
    for (const char* seed : {"50000", "50999", "51200", "51399", "51400", "52000", "59999", "1000000", "7", "1999"}) {
        writeRun(dir.path(), kRef, kTrades, std::stoull(seed));
        o = measure(dir.path(), seed, {"--h", "2", "--gate", "--expect-config-hash", hash});
        INFO("seed " << seed);
        CHECK(o.code == 2);
        CHECK(o.out.empty());
    }
}

TEST_CASE("measure: a run dir with a dealer seat needs --plumbing on seeds 1900-1999 outside the gate",
          "[dealer_tools]") {
    TempDir dir("dealer_seat");
    const auto write = [&](std::uint64_t seed, const std::string& dealers) {
        writeRun(dir.path(), kRef, kTrades, seed);
        writeFile(dir.path() / "run_meta.json",
                  "{\"seed\": " + std::to_string(seed) +
                      ", \"config_hash\": \"abcdef0123456789\"" + dealers + "}\n");
    };
    const std::string with_dealer = ", \"dealers\": [{\"seat\": 4}]";

    write(1900, with_dealer);
    Outcome o = measure(dir.path(), "1900", {"--h", "2", "--plumbing"});
    CHECK(o.code == 0);
    o = measure(dir.path(), "1900", {"--h", "2"});
    CHECK(o.code == 2);
    CHECK(o.out.empty());
    write(1999, with_dealer);
    CHECK(measure(dir.path(), "1999", {"--h", "2", "--plumbing"}).code == 0);
    write(1000, with_dealer);
    o = measure(dir.path(), "1000", {"--h", "2", "--plumbing"});
    CHECK(o.code == 2);
    CHECK(o.out.empty());
    write(2000, with_dealer);
    CHECK(measure(dir.path(), "2000", {"--h", "2", "--plumbing"}).code == 2);

    // An empty or absent dealers array is not a dealer run.
    write(7, ", \"dealers\": []");
    CHECK(measure(dir.path(), "7", {"--h", "2"}).code == 0);
    write(7, "");
    CHECK(measure(dir.path(), "7", {"--h", "2"}).code == 0);

    // The gate path takes a dealer run with its hash, on a gate seed, without --plumbing.
    write(51000, with_dealer);
    CHECK(measure(dir.path(), "51000",
                  {"--h", "2", "--gate", "--expect-config-hash", "abcdef0123456789"})
              .code == 0);
}

TEST_CASE("measure: every output line carries h, w, burn_in_from and volume_memory",
          "[dealer_tools]") {
    TempDir dir("keys");
    writeRun(dir.path(), kRef, kTrades, 7);
    Outcome o = measure(dir.path(), "7", {"--h", "2", "--w", "3", "--burn-in-from", "4",
                                          "--volume-memory", "250"});
    REQUIRE(o.code == 0);
    auto j = nlohmann::json::parse(o.out);
    CHECK(j.at("h").get<std::int64_t>() == 2);
    CHECK(j.at("w").get<std::int64_t>() == 3);
    CHECK(j.at("burn_in_from").get<std::int64_t>() == 4);
    CHECK(j.at("volume_memory").get<double>() == 250.0);
    o = measure(dir.path(), "7", {"--h", "2"});  // defaults
    REQUIRE(o.code == 0);
    j = nlohmann::json::parse(o.out);
    CHECK(j.at("w").get<std::int64_t>() == 10);
    CHECK(j.at("burn_in_from").get<std::int64_t>() == 501);
    CHECK(j.at("volume_memory").get<double>() == 1000.0);
}

TEST_CASE("measure: usage and file errors give exit code 2", "[dealer_tools]") {
    TempDir dir("errors");
    writeRun(dir.path(), kRef, kTrades, 7);
    CHECK(measure(dir.path(), "8", {"--h", "2"}).code == 2);  // run_meta says seed 7
    CHECK(measure(dir.path() / "missing", "7").code == 2);
    CHECK(measure(dir.path(), "7", {"--h", "0"}).code == 2);
    CHECK(measure(dir.path(), "7", {"--bogus", "1"}).code == 2);
    CHECK(measure(dir.path(), "seven").code == 2);
    std::ostringstream out;
    std::ostringstream err;
    const std::vector<std::string_view> none;
    CHECK(equilibrium::dealer_tools::run(none, out, err) == 2);
    const std::vector<std::string_view> help{"--help"};
    CHECK(equilibrium::dealer_tools::run(help, out, err) == 0);
}

TEST_CASE("measure: on a real full-log dealer run the burn-in mean ties to run_meta (DL-ANULL-TIE)",
          "[dealer_tools]") {
    const std::string fixture =
        std::string(EQUILIBRIUM_TEST_FIXTURES_DIR) + "/configs/dealer.json";
    std::ifstream in(fixture, std::ios::binary);
    REQUIRE(in);
    const std::string text{std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>()};
    const auto parsed = equilibrium::io::parseConfig(text);
    REQUIRE(parsed.errors.empty());
    REQUIRE(parsed.config.has_value());

    // Plumbing seeds: a dealer run dir is only measured on 1900-1999 (with --plumbing).
    for (std::uint64_t seed = 1900; seed <= 1902; ++seed) {
        Config config = *parsed.config;
        config.run.seed = seed;
        config.run.steps = 2000;
        REQUIRE(equilibrium::validate(config).empty());
        TempDir dir("real_" + std::to_string(seed));

        er::DealerSeatCollector collector(config);
        std::ofstream market(dir.path() / "market.csv", std::ios::binary);
        std::ofstream agents(dir.path() / "agents.csv", std::ios::binary);
        std::ofstream trades(dir.path() / "trades.csv", std::ios::binary);
        std::ofstream parents(dir.path() / "parents.csv", std::ios::binary);
        er::CsvFullSink sink(market, agents, trades, parents);
        SimulationEngine engine(config, collector.factory(), &sink);
        REQUIRE(engine.run(config.run.steps) == EngineStatus::Running);
        er::RunMetaInput input;
        input.config = config;
        input.steps_completed = engine.stepsCompleted();
        input.status = engine.status();
        input.log = "full";
        input.git_commit = "unknown";
        input.version = "0.1.0";
        input.stats = engine.stats();
        input.dealers = collector.collect();
        market.close();
        agents.close();
        trades.close();
        parents.close();
        const std::string meta_text = er::runMetaJson(input);
        writeFile(dir.path() / "run_meta.json", meta_text);

        const auto meta = nlohmann::json::parse(meta_text);
        const auto& dealer = meta.at("dealers").at(0);
        REQUIRE_FALSE(dealer.at("raw_markout_mean_after_burnin").is_null());
        const double dealer_mean = dealer.at("raw_markout_mean_after_burnin").get<double>();
        const double dealer_shares = dealer.at("burnin_shares").get<double>();
        REQUIRE(dealer_shares > 0.0);

        const Outcome o = measure(dir.path(), std::to_string(seed), {"--plumbing"});
        REQUIRE(o.code == 0);
        const auto j = nlohmann::json::parse(o.out);
        CHECK(j.at("steps").get<std::int64_t>() == 2000);
        CHECK(j.at("config_hash").get<std::string>() == meta.at("config_hash").get<std::string>());
        const auto& d = j.at("a_dealer_timing");
        const double tool_shares = d.at("burnin_sum_shares").get<double>();
        const double tool_mean = d.at("burnin_sum_value_shares").get<double>() / tool_shares;
        CHECK(tool_shares == dealer_shares);
        CHECK(std::abs(tool_mean - dealer_mean) <= 1e-9 * std::abs(dealer_mean));
        // The full-T statistic (ADR-010 s6) adds the observations of step T - h only.
        CHECK(j.at("a").at("burnin_sum_shares").get<double>() >= tool_shares);
        CHECK(j.at("ofi_consistent").get<bool>());
        CHECK(j.at("adverse_selection_consistent").get<bool>());
    }
}
