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

// The run_meta.json of a completed full-log run with one fixed-spread maker seat: the fields
// that `measure` reads, as the runner writes them.
nlohmann::json runMeta(std::uint64_t seed, std::size_t steps, std::size_t trades) {
    return {{"seed", seed},
            {"config_hash", "abcdef0123456789"},
            {"steps_requested", steps},
            {"steps_completed", steps},
            {"status", "running"},
            {"log", "full"},
            {"config", {{"seats", nlohmann::json::array({{{"type", "fixed_spread_maker"}}})}}},
            {"stats", {{"trades", trades}}}};
}

// Rewrites dir/run_meta.json through `change`.
template <typename Change>
void editMeta(const fs::path& dir, Change change) {
    std::ifstream in(dir / "run_meta.json", std::ios::binary);
    auto meta = nlohmann::json::parse(
        std::string{std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>()});
    in.close();
    change(meta);
    writeFile(dir / "run_meta.json", meta.dump());
}

// Writes market.csv (ref[i] is the pre-arrival reference of step i + 1), trades.csv and
// run_meta.json into `dir`.
void writeRun(const fs::path& dir, const std::vector<double>& ref,
              const std::vector<TapeTrade>& trades, std::uint64_t seed, bool with_ref = true) {
    std::ostringstream market;
    market << (with_ref ? kMarketHeader : kMarketHeaderNoRef);
    for (std::size_t i = 0; i < ref.size(); ++i) {
        const auto in_step = std::count_if(trades.begin(), trades.end(), [i](const TapeTrade& t) {
            return t.step == static_cast<std::int64_t>(i + 1);
        });
        market << (i + 1) << ",100,quiet,99,101,100,2,100,0,0," << in_step << ",0";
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
    writeFile(dir / "run_meta.json", runMeta(seed, ref.size(), trades.size()).dump());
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
    // `dealers` null leaves the diagnostics out; a non-empty one comes with its seat.
    const auto write = [&](std::uint64_t seed, const nlohmann::json& dealers) {
        writeRun(dir.path(), kRef, kTrades, seed);
        editMeta(dir.path(), [&](nlohmann::json& meta) {
            if (dealers.is_null()) {
                return;
            }
            meta["dealers"] = dealers;
            if (!dealers.empty()) {
                meta["config"]["seats"].push_back({{"type", "competitive_dealer"}});
            }
        });
    };
    const nlohmann::json with_dealer = nlohmann::json::array({{{"seat_index", 1}}});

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
    write(7, nlohmann::json::array());
    CHECK(measure(dir.path(), "7", {"--h", "2"}).code == 0);
    write(7, nullptr);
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

TEST_CASE("measure: an h beyond the run length leaves the OLS sums empty", "[dealer_tools]") {
    TempDir dir("huge_h");
    writeRun(dir.path(), kRef, kTrades, 7);
    for (const char* h : {"6", "7", "9223372036854775807"}) {
        const Outcome o = measure(dir.path(), "7", {"--h", h});
        CAPTURE(h, o.err);
        REQUIRE(o.code == 0);
        CHECK(nlohmann::json::parse(o.out).at("ols").at("n").get<std::int64_t>() == 0);
    }
}

TEST_CASE("measure: a run that is not a completed full-log run is refused", "[dealer_tools]") {
    TempDir dir("incomplete");
    const auto refused = [&](const std::string& word) {
        const Outcome o = measure(dir.path(), "7", {"--h", "2"});
        CAPTURE(word, o.err);
        CHECK(o.code == 2);
        CHECK(o.out.empty());
        CHECK(o.err.find(word) != std::string::npos);
    };
    const auto with = [&](const std::string& key, const nlohmann::json& value) {
        writeRun(dir.path(), kRef, kTrades, 7);
        editMeta(dir.path(), [&](nlohmann::json& meta) { meta[key] = value; });
    };
    with("status", "ledger_overflow");
    refused("status");
    with("log", "summary");
    refused("log");
    with("steps_requested", 10);
    refused("steps_requested");
    for (const char* key : {"status", "log", "steps_requested", "steps_completed", "stats"}) {
        writeRun(dir.path(), kRef, kTrades, 7);
        editMeta(dir.path(), [&](nlohmann::json& meta) { meta.erase(key); });
        refused(key);
    }
}

TEST_CASE("measure: a truncated or inconsistent market.csv or trades.csv is refused",
          "[dealer_tools]") {
    TempDir dir("truncated");
    const auto refused = [&] {
        const Outcome o = measure(dir.path(), "7", {"--h", "2"});
        CAPTURE(o.err);
        CHECK(o.code == 2);
        CHECK(o.out.empty());
    };
    // Cuts dir/name after its first `lines` lines.
    const auto cut = [&](const char* name, std::size_t lines) {
        std::ifstream in(dir.path() / name, std::ios::binary);
        std::string kept;
        std::string line;
        for (std::size_t i = 0; i < lines && std::getline(in, line); ++i) {
            kept += line + '\n';
        }
        in.close();
        writeFile(dir.path() / name, kept);
    };
    // trades.csv cut to its header.
    writeRun(dir.path(), kRef, kTrades, 7);
    cut("trades.csv", 1);
    refused();
    // Both files cut at the end of step 5.
    writeRun(dir.path(), kRef, kTrades, 7);
    cut("market.csv", 6);
    cut("trades.csv", 6);
    refused();
    // The totals agree and the per-step counts do not: the last trade is in step 5, not 6.
    writeRun(dir.path(), kRef, kTrades, 7);
    std::vector<TapeTrade> moved = kTrades;
    moved.back().step = 5;
    std::ostringstream tape;
    tape << "step,seq,price,qty,aggressor\n";
    for (std::size_t i = 0; i < moved.size(); ++i) {
        tape << moved[i].step << ',' << (i + 1) << ",100," << moved[i].qty << ",buy\n";
    }
    writeFile(dir.path() / "trades.csv", tape.str());
    refused();
    // run_meta counts another number of trades.
    writeRun(dir.path(), kRef, kTrades, 7);
    editMeta(dir.path(), [](nlohmann::json& meta) { meta["stats"]["trades"] = 7; });
    refused();
}

TEST_CASE("measure: run_meta numbers that are not non-negative integers are refused",
          "[dealer_tools]") {
    TempDir dir("meta_numbers");
    for (const nlohmann::json& seed :
         {nlohmann::json(7.9), nlohmann::json(1e30), nlohmann::json(-7), nlohmann::json("7")}) {
        writeRun(dir.path(), kRef, kTrades, 7);
        editMeta(dir.path(), [&](nlohmann::json& meta) { meta["seed"] = seed; });
        const Outcome o = measure(dir.path(), "7", {"--h", "2"});
        CAPTURE(seed.dump(), o.err);
        CHECK(o.code == 2);
        CHECK(o.out.empty());
        CHECK(o.err.find("seed") != std::string::npos);
    }
    writeRun(dir.path(), kRef, kTrades, 7);
    editMeta(dir.path(), [](nlohmann::json& meta) { meta["steps_completed"] = 6.0; });
    CHECK(measure(dir.path(), "7", {"--h", "2"}).code == 2);
}

TEST_CASE("measure: the dealer seat comes from the resolved config and the diagnostics match it",
          "[dealer_tools]") {
    TempDir dir("dealer_meta");
    const nlohmann::json seat = {{"type", "competitive_dealer"}};
    const nlohmann::json one = nlohmann::json::array({{{"seat_index", 1}}});
    const auto code = [&](const auto& change) {
        writeRun(dir.path(), kRef, kTrades, 1900);
        editMeta(dir.path(), change);
        return measure(dir.path(), "1900", {"--h", "2", "--plumbing"}).code;
    };
    // A dealer seat whose diagnostics are missing, malformed or of another count.
    CHECK(code([&](nlohmann::json& m) { m["config"]["seats"].push_back(seat); }) == 2);
    for (const nlohmann::json& dealers :
         {nlohmann::json::object(), nlohmann::json::array(), nlohmann::json("x")}) {
        CHECK(code([&](nlohmann::json& m) {
                  m["config"]["seats"].push_back(seat);
                  m["dealers"] = dealers;
              }) == 2);
    }
    CHECK(code([&](nlohmann::json& m) {
              m["config"]["seats"].push_back(seat);
              m["config"]["seats"].push_back(seat);
              m["dealers"] = one;
          }) == 2);
    // Diagnostics without a seat.
    CHECK(code([&](nlohmann::json& m) { m["dealers"] = one; }) == 2);
    // No readable seat configuration.
    CHECK(code([](nlohmann::json& m) { m.erase("config"); }) == 2);
    CHECK(code([](nlohmann::json& m) { m["config"]["seats"] = nlohmann::json::object(); }) == 2);
    CHECK(code([](nlohmann::json& m) { m["config"]["seats"][0].erase("type"); }) == 2);
    // The consistent forms.
    CHECK(code([](nlohmann::json&) {}) == 0);
    CHECK(code([&](nlohmann::json& m) {
              m["config"]["seats"].push_back(seat);
              m["dealers"] = one;
          }) == 0);
}

TEST_CASE("measure: --gate and --expect-config-hash go together and exclude --plumbing",
          "[dealer_tools]") {
    TempDir dir("flags");
    const std::string hash = "abcdef0123456789";
    writeRun(dir.path(), kRef, kTrades, 7);
    Outcome o = measure(dir.path(), "7", {"--h", "2", "--expect-config-hash", "0000000000000000"});
    CHECK(o.code == 2);
    CHECK(o.out.empty());
    writeRun(dir.path(), kRef, kTrades, 51000);
    o = measure(dir.path(), "51000",
                {"--h", "2", "--gate", "--expect-config-hash", hash, "--plumbing"});
    CHECK(o.code == 2);
    CHECK(o.out.empty());
}

TEST_CASE("measure: a trade with a seq, price or qty out of bounds is refused",
          "[dealer_tools]") {
    TempDir dir("trade_bounds");
    // One trade in step 1 (seq, price, qty), then one in step 2.
    const auto code = [&](const std::string& first, const std::string& second) {
        writeRun(dir.path(), kRef, {{1, 'B', 10}, {2, 'S', 4}}, 7);
        writeFile(dir.path() / "trades.csv",
                  "step,seq,price,qty,aggressor\n1," + first + ",buy\n2," + second + ",sell\n");
        return measure(dir.path(), "7", {"--h", "2"}).code;
    };
    CHECK(code("1,100,10", "2,100,4") == 0);
    CHECK(code("1,1,1", "2,1000000000,100000") == 0);
    CHECK(code("1,100,10", "1,100,4") == 2);  // duplicate seq
    CHECK(code("1,100,10", "3,100,4") == 2);  // gap
    CHECK(code("2,100,10", "3,100,4") == 2);  // does not start at 1
    CHECK(code("1,100,0", "2,100,4") == 2);
    CHECK(code("1,100,100001", "2,100,4") == 2);
    CHECK(code("1,0,10", "2,100,4") == 2);
    CHECK(code("1,1000000001,10", "2,100,4") == 2);
}

TEST_CASE("measure: a result line that cannot be written is exit code 2", "[dealer_tools]") {
    // Accepts the bytes and fails when flushed, as a full disk does.
    struct FailsOnFlush : std::stringbuf {
        int sync() override { return -1; }
    };
    TempDir dir("stdout");
    writeRun(dir.path(), kRef, kTrades, 7);
    const std::string run_dir = dir.path().string();
    const std::vector<std::string_view> args{"measure", "--run-dir", run_dir, "--seed", "7",
                                             "--h",     "2"};
    FailsOnFlush buffer;
    std::ostream out(&buffer);
    std::ostringstream err;
    CHECK(equilibrium::dealer_tools::run(args, out, err) == 2);
    CHECK(err.str().find("cannot write") != std::string::npos);
}
