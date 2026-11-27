#include <catch2/catch_test_macros.hpp>

#include <nlohmann/json.hpp>

#include <charconv>
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <sstream>
#include <string>
#include <string_view>
#include <vector>

#include "equilibrium/config.hpp"
#include "equilibrium/engine.hpp"
#include "equilibrium/run_summary.hpp"
#include "equilibrium/step_sink.hpp"
#include "equilibrium_io/config_json.hpp"
#include "output.hpp"

namespace er = equilibrium::runner;
using equilibrium::AgentId;
using equilibrium::AgentState;
using equilibrium::Config;
using equilibrium::EngineStatus;
using equilibrium::FixedSpreadMakerConfig;
using equilibrium::InformedTraderConfig;
using equilibrium::InstitutionalTraderConfig;
using equilibrium::ParentRecord;
using equilibrium::Regime;
using equilibrium::SimulationEngine;
using equilibrium::StepSnapshot;
using equilibrium::SummaryAccumulator;
using equilibrium::TradeRecord;

namespace {

Config makerConfig(std::uint64_t seed, std::int64_t steps) {
    Config config;
    config.run.seed = seed;
    config.run.steps = steps;
    config.seats.emplace_back(FixedSpreadMakerConfig{});
    return config;
}

std::vector<std::string> split(const std::string& text, char sep) {
    std::vector<std::string> parts;
    std::size_t start = 0;
    while (true) {
        const std::size_t pos = text.find(sep, start);
        if (pos == std::string::npos) {
            parts.push_back(text.substr(start));
            return parts;
        }
        parts.push_back(text.substr(start, pos - start));
        start = pos + 1;
    }
}

// Lines of a CSV text, header first. The text must end with '\n' and contain no '\r'.
std::vector<std::string> lines(const std::string& text) {
    REQUIRE_FALSE(text.empty());
    REQUIRE(text.back() == '\n');
    REQUIRE(text.find('\r') == std::string::npos);
    std::vector<std::string> result = split(text, '\n');
    result.pop_back();  // the empty piece after the final '\n'
    return result;
}

std::int64_t toInt(const std::string& s) {
    std::int64_t value = 0;
    const auto [ptr, ec] = std::from_chars(s.data(), s.data() + s.size(), value);
    REQUIRE(ec == std::errc{});
    REQUIRE(ptr == s.data() + s.size());
    return value;
}

double toDouble(const std::string& s) {
    double value = 0.0;
    const auto [ptr, ec] = std::from_chars(s.data(), s.data() + s.size(), value);
    REQUIRE(ec == std::errc{});
    REQUIRE(ptr == s.data() + s.size());
    return value;
}

struct FullRun {
    std::string market;
    std::string agents;
    std::string trades;
    std::string parents;
    std::int64_t steps_completed = 0;
    equilibrium::EngineStats stats;
    std::size_t accounts = 0;
};

FullRun runFull(const Config& config) {
    std::ostringstream market;
    std::ostringstream agents;
    std::ostringstream trades;
    std::ostringstream parents;
    er::CsvFullSink sink(market, agents, trades, parents);
    SimulationEngine engine(config, &sink);
    REQUIRE(engine.run(config.run.steps) == EngineStatus::Running);
    FullRun run;
    run.market = market.str();
    run.agents = agents.str();
    run.trades = trades.str();
    run.parents = parents.str();
    run.steps_completed = engine.stepsCompleted();
    run.stats = engine.stats();
    run.accounts = config.seats.size() + 1;
    return run;
}

constexpr const char* kMarketHeader =
    "step,fundamental,regime,best_bid,best_ask,mid,spread,reference_price,bid_depth,ask_depth,"
    "trades,volume,pre_arrival_ref\n";
constexpr const char* kAgentsHeader = "step,agent,inventory,cash,pnl_mid,pnl_fund,volume,fills\n";
constexpr const char* kTradesHeader =
    "step,seq,price,qty,aggressor,resting_agent,incoming_agent\n";
constexpr const char* kParentsHeader =
    "agent,start_step,end_step,side,parent_qty,filled_qty,filled_notional,arrival_reference,"
    "unfilled_qty\n";

}  // namespace

TEST_CASE("fnv1a64 matches the standard test vectors", "[output]") {
    CHECK(er::fnv1a64("") == 0xcbf29ce484222325ULL);
    CHECK(er::fnv1a64("a") == 0xaf63dc4c8601ec8cULL);
    CHECK(er::fnv1a64("foobar") == 0x85944171f73967e8ULL);
}

TEST_CASE("hex16 writes 16 lower-case digits", "[output]") {
    CHECK(er::hex16(0) == "0000000000000000");
    CHECK(er::hex16(0xcbf29ce484222325ULL) == "cbf29ce484222325");
    CHECK(er::hex16(0xAF63DC4C8601EC8CULL) == "af63dc4c8601ec8c");
}

TEST_CASE("config hash ignores run.seed and depends on run.steps", "[output]") {
    const Config a = makerConfig(1, 300);
    const Config b = makerConfig(999, 300);
    const Config c = makerConfig(1, 301);
    const std::string hash = er::configHash(a);
    CHECK(hash.size() == 16);
    CHECK(hash.find_first_not_of("0123456789abcdef") == std::string::npos);
    CHECK(er::configHash(b) == hash);
    CHECK(er::configHash(c) != hash);
    Config d = a;
    std::get<FixedSpreadMakerConfig>(d.seats[0]).quote_qty = 11;
    CHECK(er::configHash(d) != hash);
}

namespace {

// The canonical hash of a committed config file (seed zeroed, as configHash does).
std::string hashOfRepoConfig(const std::string& relative_path) {
    const std::filesystem::path path =
        std::filesystem::path(EQUILIBRIUM_REPO_CONFIGS_DIR) / relative_path;
    std::ifstream in(path, std::ios::binary);
    REQUIRE(in.good());
    std::stringstream buffer;
    buffer << in.rdbuf();
    const auto parsed = equilibrium::io::parseConfig(buffer.str());
    REQUIRE(parsed.errors.empty());
    REQUIRE(parsed.config.has_value());
    return er::configHash(*parsed.config);
}

}  // namespace

// Adding the competitive_dealer seat must not change the canonical form of any existing
// config (ADR-010 s7): these are the hashes of the committed configs from before the seat
// existed. T's is the 4a attempt-1 report's (.10x/sanity/phase-4a-attempt1-report.md);
// phase3_f's was computed with the runner built at 7c041b2, before the seat was added.
TEST_CASE("config hashes of the committed configs are unchanged", "[output]") {
    CHECK(hashOfRepoConfig("phase4a/T.json") == "65acb9acbc16a694");
    CHECK(hashOfRepoConfig("phase3_f.json") == "9211aa76f603bd2d");
}

TEST_CASE("formatDouble is the shortest form that reads back exactly", "[output]") {
    for (const double value : {0.0, 1.0, -2.5, 0.1, 1.0 / 3.0, 10000.0, 123456789.123456789,
                               1e-300, 1.7976931348623157e308, -0.0001234}) {
        const std::string text = er::formatDouble(value);
        INFO("value text " << text);
        CHECK(toDouble(text) == value);
    }
    CHECK(er::formatDouble(0.1) == "0.1");
    CHECK(er::formatDouble(99.0) == "99");
}

TEST_CASE("CsvFullSink writes the exact headers", "[output]") {
    std::ostringstream market;
    std::ostringstream agents;
    std::ostringstream trades;
    std::ostringstream parents;
    const er::CsvFullSink sink(market, agents, trades, parents);
    CHECK(parents.str() == kParentsHeader);
    CHECK(market.str() == kMarketHeader);
    CHECK(agents.str() == kAgentsHeader);
    CHECK(trades.str() == kTradesHeader);
}

TEST_CASE("CsvFullSink on an engine run: row counts and conservation", "[output]") {
    const Config config = makerConfig(11, 300);
    const FullRun run = runFull(config);
    REQUIRE(run.steps_completed == 300);

    const auto market = lines(run.market);
    const auto agents = lines(run.agents);
    const auto trades = lines(run.trades);
    CHECK(market.front() + "\n" == kMarketHeader);
    CHECK(agents.front() + "\n" == kAgentsHeader);
    CHECK(trades.front() + "\n" == kTradesHeader);

    REQUIRE(market.size() == 1 + 300);
    REQUIRE(agents.size() == 1 + 300 * run.accounts);

    // market.csv: 13 fields per row, step numbers 1..300, trade counts add up.
    std::int64_t trade_total = 0;
    for (std::size_t i = 1; i < market.size(); ++i) {
        const auto fields = split(market[i], ',');
        REQUIRE(fields.size() == 13);
        CHECK(toInt(fields[0]) == static_cast<std::int64_t>(i));
        CHECK((fields[2] == "quiet" || fields[2] == "stressed"));
        CHECK(toDouble(fields[1]) > 0.0);
        trade_total += toInt(fields[10]);
        CHECK(toDouble(fields[12]) > 0.0);  // pre_arrival_ref, the last column
    }
    CHECK(trade_total == run.stats.trades);
    CHECK(static_cast<std::int64_t>(trades.size()) - 1 == trade_total);
    CHECK(trade_total > 0);

    // agents.csv: per step, every account in id order, inventories and cash sum to 0.
    for (std::int64_t step = 1; step <= 300; ++step) {
        std::int64_t inventory_sum = 0;
        std::int64_t cash_sum = 0;
        for (std::size_t account = 0; account < run.accounts; ++account) {
            const std::size_t row = 1 + static_cast<std::size_t>(step - 1) * run.accounts + account;
            const auto fields = split(agents[row], ',');
            REQUIRE(fields.size() == 8);
            CHECK(toInt(fields[0]) == step);
            CHECK(toInt(fields[1]) == static_cast<std::int64_t>(account));
            inventory_sum += toInt(fields[2]);
            cash_sum += toInt(fields[3]);
            CHECK(toInt(fields[6]) >= 0);
            CHECK(toInt(fields[7]) >= 0);
        }
        CHECK(inventory_sum == 0);
        CHECK(cash_sum == 0);
    }

    // trades.csv: 7 fields, aggressor words, ascending step.
    std::int64_t previous_step = 0;
    for (std::size_t i = 1; i < trades.size(); ++i) {
        const auto fields = split(trades[i], ',');
        REQUIRE(fields.size() == 7);
        const std::int64_t step = toInt(fields[0]);
        CHECK(step >= previous_step);
        previous_step = step;
        CHECK(toInt(fields[2]) > 0);
        CHECK(toInt(fields[3]) > 0);
        CHECK((fields[4] == "buy" || fields[4] == "sell"));
    }
}

TEST_CASE("CsvFullSink leaves the empty fields of a one-sided book empty", "[output]") {
    std::ostringstream market;
    std::ostringstream agents;
    std::ostringstream trades;
    std::ostringstream parents;
    er::CsvFullSink sink(market, agents, trades, parents);

    const std::vector<AgentState> accounts = {
        {AgentId{0}, -3, 1000, 12.5, -0.25, 7, 2},
        {AgentId{1}, 3, -1000, 0.0, 1.0 / 3.0, 7, 2},
    };
    const std::vector<TradeRecord> records = {
        {5, 99, 4, equilibrium::Side::Sell, AgentId{1}, AgentId{0}},
    };
    StepSnapshot snapshot;
    snapshot.step = 3;
    snapshot.fundamental = 100.5;
    snapshot.regime = Regime::Stressed;
    snapshot.best_bid = 99;
    snapshot.best_ask = std::nullopt;
    snapshot.reference_price = 99.0;
    snapshot.pre_arrival_ref = 98.5;
    snapshot.bid_depth = 10;
    snapshot.ask_depth = 0;
    snapshot.trades = 1;
    snapshot.volume = 4;
    snapshot.agents = accounts;
    snapshot.trade_records = records;
    sink.onStep(snapshot);

    CHECK(market.str() == std::string(kMarketHeader) + "3,100.5,stressed,99,,,,99,10,0,1,4,98.5\n");
    CHECK(trades.str() == std::string(kTradesHeader) + "3,5,99,4,sell,1,0\n");
    const auto agent_lines = lines(agents.str());
    REQUIRE(agent_lines.size() == 3);
    CHECK(agent_lines[1] == "3,0,-3,1000,12.5,-0.25,7,2");
    const auto second = split(agent_lines[2], ',');
    REQUIRE(second.size() == 8);
    CHECK(toDouble(second[5]) == 1.0 / 3.0);
}

TEST_CASE("CsvFullSink writes mid and spread when both sides exist", "[output]") {
    std::ostringstream market;
    std::ostringstream agents;
    std::ostringstream trades;
    std::ostringstream parents;
    er::CsvFullSink sink(market, agents, trades, parents);
    StepSnapshot snapshot;
    snapshot.step = 1;
    snapshot.fundamental = 10000.0;
    snapshot.best_bid = 9998;
    snapshot.best_ask = 10003;
    snapshot.reference_price = 10000.5;
    snapshot.pre_arrival_ref = 10001;
    sink.onStep(snapshot);
    CHECK(market.str() ==
          std::string(kMarketHeader) + "1,10000,quiet,9998,10003,10000.5,5,10000.5,0,0,0,0,10001\n");
}

TEST_CASE("CsvFullSink writes one parents.csv row per ParentRecord, with unfilled_qty",
          "[output]") {
    std::ostringstream market;
    std::ostringstream agents;
    std::ostringstream trades;
    std::ostringstream parents;
    er::CsvFullSink sink(market, agents, trades, parents);

    ParentRecord first;
    first.agent = AgentId{3};
    first.start_step = 101;
    first.end_step = 160;
    first.side = equilibrium::Side::Buy;
    first.parent_qty = 500;
    first.filled_qty = 430;
    first.filled_notional = 4'300'215;
    first.arrival_reference = 9'999.5;
    ParentRecord second = first;
    second.agent = AgentId{4};
    second.side = equilibrium::Side::Sell;
    second.filled_qty = 500;
    second.filled_notional = 5'000'000;
    second.arrival_reference = 10'000.0;
    const std::vector<ParentRecord> records = {first, second};

    StepSnapshot quiet;  // no parents: no rows
    quiet.step = 1;
    sink.onStep(quiet);
    StepSnapshot snapshot;
    snapshot.step = 160;
    snapshot.parent_records = records;
    sink.onStep(snapshot);

    CHECK(parents.str() == std::string(kParentsHeader) +
                               "3,101,160,buy,500,430,4300215,9999.5,70\n"
                               "4,101,160,sell,500,500,5000000,10000,0\n");
}

TEST_CASE("CsvFullSink on an engine run with an institutional seat: parents.csv matches the "
          "records",
          "[output]") {
    Config config = makerConfig(61, 700);
    InformedTraderConfig informed;
    informed.entry_threshold_ticks = 3.0;
    informed.exit_threshold_ticks = 1.0;
    informed.inventory_cap = 100;
    informed.order_qty = 10;
    informed.lag_steps = 0;
    InstitutionalTraderConfig inst;
    inst.parent_qty = 200;
    inst.duration_steps = 40;
    inst.slices = 4;
    inst.gap_steps = 60;
    inst.limit_offset_ticks = 2.0;
    config.seats.emplace_back(informed);  // AgentId 2
    config.seats.emplace_back(inst);      // AgentId 3

    const FullRun run = runFull(config);
    REQUIRE(run.steps_completed == 700);
    const auto rows = lines(run.parents);
    CHECK(rows.front() + "\n" == kParentsHeader);
    // Parent p starts at 61 + 100p and ends 39 steps later: 61..100, 161..200, ... 661..700.
    REQUIRE(rows.size() == 1 + 7);
    for (std::size_t p = 0; p < 7; ++p) {
        const auto fields = split(rows[1 + p], ',');
        REQUIRE(fields.size() == 9);
        CHECK(toInt(fields[0]) == 3);
        CHECK(toInt(fields[1]) == static_cast<std::int64_t>(61 + 100 * p));
        CHECK(toInt(fields[2]) == static_cast<std::int64_t>(100 + 100 * p));
        CHECK((fields[3] == "buy" || fields[3] == "sell"));
        CHECK(toInt(fields[4]) == 200);
        const std::int64_t filled = toInt(fields[5]);
        CHECK(filled >= 0);
        CHECK(filled <= 200);
        CHECK((filled == 0) == (toInt(fields[6]) == 0));
        CHECK(toDouble(fields[7]) > 0.0);
        CHECK(toInt(fields[8]) == 200 - filled);
    }
}

TEST_CASE("Two runs with one seed write byte-identical CSV text", "[output]") {
    const Config config = makerConfig(23, 200);
    const FullRun first = runFull(config);
    const FullRun second = runFull(config);
    CHECK(first.market == second.market);
    CHECK(first.agents == second.agents);
    CHECK(first.trades == second.trades);
    CHECK(first.parents == second.parents);
    const FullRun other = runFull(makerConfig(24, 200));
    CHECK(first.market != other.market);
}

TEST_CASE("Summary rows: header, one row per account, status word", "[output]") {
    const Config config = makerConfig(31, 150);
    SummaryAccumulator acc;
    er::EdgeAccumulator edge(static_cast<double>(config.market.opening_price_ticks));
    er::FanOutSink both({&acc, &edge});
    SimulationEngine engine(config, &both);
    REQUIRE(engine.run(config.run.steps) == EngineStatus::Running);

    std::ostringstream out;
    er::writeSummaryHeader(out);
    REQUIRE(er::writeSummaryRows(out, 31, acc, edge, engine.status()));
    REQUIRE(er::writeSummaryRows(out, 32, acc, edge, EngineStatus::LedgerOverflow));
    const auto rows = lines(out.str());
    REQUIRE(rows.size() == 1 + 2 * 2);
    CHECK(rows[0] ==
          "seed,agent,final_inventory,final_cash,final_pnl_mid,final_pnl_fund,max_drawdown_fund,"
          "mean_sq_inventory,volume,fills,steps,status,edge_fund,inventory_fund");
    for (std::size_t i = 1; i < rows.size(); ++i) {
        const auto fields = split(rows[i], ',');
        REQUIRE(fields.size() == 14);
        CHECK(toInt(fields[0]) == (i <= 2 ? 31 : 32));
        CHECK(toInt(fields[1]) == static_cast<std::int64_t>((i - 1) % 2));
        CHECK(toInt(fields[10]) == 150);
        CHECK(fields[11] == (i <= 2 ? "running" : "ledger_overflow"));
        const auto& account_edge = edge.edges().at((i - 1) % 2);
        CHECK(toDouble(fields[12]) == account_edge.edge_fund);
        CHECK(toDouble(fields[13]) == account_edge.inventory_fund);
    }
    const auto& summary = acc.summaries().at(1);
    const auto maker = split(rows[2], ',');
    CHECK(toInt(maker[2]) == summary.final_inventory);
    CHECK(toInt(maker[3]) == summary.final_cash);
    CHECK(toDouble(maker[4]) == summary.final_pnl_mid);
    CHECK(toDouble(maker[5]) == summary.final_pnl_fund);
    CHECK(toDouble(maker[6]) == summary.max_drawdown_fund);
    CHECK(toDouble(maker[7]) == summary.mean_sq_inventory);
    CHECK(toInt(maker[8]) == summary.volume);
    CHECK(toInt(maker[9]) == summary.fills);
}

TEST_CASE("runMetaJson has every key and the config reads back", "[output]") {
    const Config config = makerConfig(41, 120);
    SimulationEngine engine(config);
    REQUIRE(engine.run(config.run.steps) == EngineStatus::Running);

    er::RunMetaInput input;
    input.config = config;
    input.steps_completed = engine.stepsCompleted();
    input.status = engine.status();
    input.log = "full";
    input.git_commit = "0123456789abcdef0123456789abcdef01234567-dirty";
    input.version = "9.9.9";
    input.stats = engine.stats();

    const std::string text = er::runMetaJson(input);
    REQUIRE(text.back() == '\n');
    const nlohmann::json meta = nlohmann::json::parse(text);
    REQUIRE(meta.is_object());
    CHECK(meta.size() == 11);
    CHECK(meta.at("seed").get<std::uint64_t>() == 41U);
    CHECK(meta.at("steps_requested").get<std::int64_t>() == 120);
    CHECK(meta.at("steps_completed").get<std::int64_t>() == 120);
    CHECK(meta.at("status").get<std::string>() == "running");
    CHECK(meta.at("log").get<std::string>() == "full");
    CHECK(meta.at("config_hash").get<std::string>() == er::configHash(config));
    CHECK(meta.at("git_commit").get<std::string>() == input.git_commit);
    CHECK(meta.at("version").get<std::string>() == "9.9.9");

    const auto parsed = equilibrium::io::parseConfig(meta.at("config").dump());
    REQUIRE(parsed.errors.empty());
    REQUIRE(parsed.config.has_value());
    CHECK(*parsed.config == config);

    const auto& seats = meta.at("seats");
    REQUIRE(seats.is_array());
    REQUIRE(seats.size() == 1);
    CHECK(seats[0].at("agent").get<int>() == 1);
    CHECK(seats[0].at("type").get<std::string>() == "fixed_spread_maker");

    const auto& stats = meta.at("stats");
    REQUIRE(stats.is_object());
    CHECK(stats.size() == 8);
    CHECK(stats.at("orders_submitted").get<std::int64_t>() == input.stats.orders_submitted);
    CHECK(stats.at("trades").get<std::int64_t>() == input.stats.trades);
    CHECK(stats.at("noise_orders").get<std::int64_t>() == input.stats.noise_orders);
    CHECK(stats.at("noise_dropped_price").get<std::int64_t>() == input.stats.noise_dropped_price);
    CHECK(stats.at("noise_expired").get<std::int64_t>() == input.stats.noise_expired);
    CHECK(stats.at("rejected_orders").get<std::int64_t>() == input.stats.rejected_orders);
    CHECK(stats.at("rejected_cancels").get<std::int64_t>() == input.stats.rejected_cancels);
    CHECK(stats.at("maker_marketable").get<std::int64_t>() == input.stats.maker_marketable);
    CHECK(input.stats.trades > 0);
}

TEST_CASE("runMetaJson names the type of every seat", "[output]") {
    Config config = makerConfig(42, 10);
    config.seats.emplace_back(InformedTraderConfig{});
    config.seats.emplace_back(InstitutionalTraderConfig{});
    er::RunMetaInput input;
    input.config = config;
    input.log = "full";
    input.git_commit = "unknown";
    input.version = "0.1.0";
    const nlohmann::json meta = nlohmann::json::parse(er::runMetaJson(input));
    const auto& seats = meta.at("seats");
    REQUIRE(seats.size() == 3);
    const std::vector<std::string> expected = {"fixed_spread_maker", "informed_trader",
                                               "institutional_trader"};
    for (std::size_t i = 0; i < 3; ++i) {
        CHECK(seats[i].at("agent").get<std::size_t>() == i + 1);
        CHECK(seats[i].at("type").get<std::string>() == expected[i]);
    }
    // The config in the file reads back, trader seats included.
    const auto parsed = equilibrium::io::parseConfig(meta.at("config").dump());
    REQUIRE(parsed.config.has_value());
    CHECK(*parsed.config == config);
}

TEST_CASE("runMetaJson names a halted run and the largest seed", "[output]") {
    Config config = makerConfig(18446744073709551615ULL, 50);
    er::RunMetaInput input;
    input.config = config;
    input.steps_completed = 17;
    input.status = EngineStatus::LedgerOverflow;
    input.log = "summary";
    input.git_commit = "unknown";
    input.version = "0.1.0";
    const nlohmann::json meta = nlohmann::json::parse(er::runMetaJson(input));
    CHECK(meta.at("seed").get<std::uint64_t>() == 18446744073709551615ULL);
    CHECK(meta.at("status").get<std::string>() == "ledger_overflow");
    CHECK(meta.at("steps_completed").get<std::int64_t>() == 17);
    CHECK(meta.at("steps_requested").get<std::int64_t>() == 50);
    CHECK(meta.at("log").get<std::string>() == "summary");
    CHECK(meta.at("config_hash").get<std::string>() == er::configHash(config));
}

TEST_CASE("CsvFullSink writes pre_arrival_ref as the last market.csv column", "[output]") {
    const Config config = makerConfig(12, 50);
    const FullRun run = runFull(config);
    const auto market = lines(run.market);
    REQUIRE(market.size() == 1 + 50);
    const auto header = split(market.front(), ',');
    REQUIRE(header.size() == 13);
    CHECK(header.back() == "pre_arrival_ref");
    // The step's end-of-step reference is column 7; the pre-arrival value is a reference
    // price too, so it is a half-integer.
    for (std::size_t i = 1; i < market.size(); ++i) {
        const auto fields = split(market[i], ',');
        REQUIRE(fields.size() == 13);
        const double pre = toDouble(fields[12]);
        CHECK(pre * 2.0 == static_cast<double>(static_cast<std::int64_t>(pre * 2.0)));
    }
}
