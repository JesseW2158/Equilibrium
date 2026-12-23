// The quote log (ADR-011 s8 "Quote log", s9).
#include <catch2/catch_test_macros.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <memory>
#include <optional>
#include <sstream>
#include <string>
#include <utility>
#include <vector>

#include "../core/engine_test_agents.hpp"
#include "../core/learn_test_config.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/engine.hpp"
#include "files.hpp"
#include "output.hpp"
#include "quote_log.hpp"
#include "run_seed.hpp"
#include "temp_dir.hpp"

namespace er = equilibrium::runner;
namespace et = equilibrium::engine_test;
using equilibrium::AgentAction;
using equilibrium::AgentId;
using equilibrium::BookView;
using equilibrium::Config;
using equilibrium::LevelSummary;
using equilibrium::OrderRequest;
using equilibrium::OrderType;
using equilibrium::Price;
using equilibrium::Qty;
using equilibrium::Seat;
using equilibrium::SeatFactory;
using equilibrium::SeatRole;
using equilibrium::Side;
using equilibrium::SimulationEngine;

namespace {

struct Book {
    std::vector<LevelSummary> bids;
    std::vector<LevelSummary> asks;
};

struct InventorySink final : equilibrium::StepSink {
    std::vector<Qty> dealer;  // the inventory of AgentId 1 after each step
    void onStep(const equilibrium::StepSnapshot& s) override {
        for (const auto& a : s.agents) {
            if (a.agent == AgentId{1}) {
                dealer.push_back(a.inventory);
            }
        }
    }
};

}  // namespace

TEST_CASE("the quote log equals the dealer's resting orders at the end of the maker phase",
          "[quotes]") {
    // One dealer and one probe trader, no noise: at the probe's act the book holds exactly
    // the dealer's quotes. The probe's market orders fill them, so the dealer's inventory
    // reaches its limit and it quotes one side only.
    Config config = equilibrium::learn_test::base(5, 30);
    config.noise.arrival_rate = 0.0;
    auto dealer = equilibrium::learn_test::dealer();
    dealer.inventory_limit_shares = 10;
    config.seats = {dealer, equilibrium::FixedSpreadMakerConfig{}};

    std::vector<Book> seen;
    const SeatFactory inner = [&](const equilibrium::MarketGenerator& market) {
        std::vector<Seat> seats = equilibrium::makeSeats(config, market);
        auto probe = std::make_unique<et::ScriptedAgent>(
            [&seen](const BookView& view, std::int64_t call) {
                seen.push_back({view.depth(Side::Buy, 8), view.depth(Side::Sell, 8)});
                AgentAction action;
                if (call % 4 == 1) {
                    action.orders.push_back(
                        OrderRequest{call % 8 == 1 ? Side::Sell : Side::Buy, OrderType::Market, 0,
                                     call % 8 == 1 ? 10 : 20});
                }
                return action;
            });
        seats[1] = Seat{SeatRole::Trader, std::move(probe)};
        return seats;
    };
    std::vector<er::QuoteRow> rows;
    InventorySink sink;
    SimulationEngine engine(config, er::withQuoteLog(inner, config, rows), &sink);
    REQUIRE(engine.run(config.run.steps) == equilibrium::EngineStatus::Running);
    CHECK(engine.stats().rejected_orders == 0);
    CHECK(engine.stats().maker_marketable == 0);

    REQUIRE(rows.size() == 30);
    REQUIRE(seen.size() == 30);
    int one_sided = 0;
    int replaced = 0;
    for (std::size_t t = 0; t < rows.size(); ++t) {
        INFO("step " << t + 1);
        const er::QuoteRow& row = rows[t];
        CHECK(row.step == static_cast<std::int64_t>(t + 1));
        CHECK(row.agent == 1);
        CHECK(row.inventory_before_act == (t == 0 ? 0 : sink.dealer[t - 1]));
        const auto price = [](const std::vector<LevelSummary>& levels) -> std::optional<Price> {
            if (levels.empty()) {
                return std::nullopt;
            }
            return levels.front().price;
        };
        CHECK(seen[t].bids.size() <= 1);
        CHECK(seen[t].asks.size() <= 1);
        CHECK(row.bid == price(seen[t].bids));
        CHECK(row.ask == price(seen[t].asks));
        one_sided += row.bid.has_value() != row.ask.has_value() ? 1 : 0;
        replaced += t > 0 && (row.bid != rows[t - 1].bid || row.ask != rows[t - 1].ask) ? 1 : 0;
    }
    CHECK(one_sided > 0);
    CHECK(replaced > 0);
}

TEST_CASE("a rejected order is recorded as posted and shows only in rejected_orders",
          "[quotes]") {
    Config config = equilibrium::learn_test::base(5, 3);
    config.seats = {equilibrium::learn_test::dealer()};
    const SeatFactory inner = [](const equilibrium::MarketGenerator&) {
        std::vector<Seat> seats;
        seats.push_back(Seat{SeatRole::Maker, std::make_unique<et::ScriptedAgent>(
                                                  [](const BookView&, std::int64_t) {
                                                      AgentAction action;
                                                      action.orders.push_back(OrderRequest{
                                                          Side::Buy, OrderType::Limit, 0, 10});
                                                      return action;
                                                  })});
        return seats;
    };
    std::vector<er::QuoteRow> rows;
    SimulationEngine engine(config, er::withQuoteLog(inner, config, rows));
    REQUIRE(engine.run(config.run.steps) == equilibrium::EngineStatus::Running);
    REQUIRE(rows.size() == 3);
    CHECK(rows[0].bid == std::optional<Price>(0));
    CHECK(engine.stats().rejected_orders == 3);
}

TEST_CASE("quotes.csv is ordered by step then agent with empty fields for absent sides",
          "[quotes]") {
    std::ostringstream out;
    er::writeQuotesCsv(out, {{2, 5, 99, 101, -10}, {1, 6, std::nullopt, 102, 0}, {1, 5, 98, {}, 7}});
    CHECK(out.str() ==
          "step,agent,bid,ask,inventory_before_act\n"
          "1,5,98,,7\n"
          "1,6,,102,0\n"
          "2,5,99,101,-10\n");
}

TEST_CASE("the quote log changes no byte of a full run of configs/phase4b/D.json", "[quotes]") {
    equilibrium::test::TempDir dir("quote_neutral");
    std::ostringstream err;
    Config config;
    REQUIRE(er::loadConfig(std::string(EQUILIBRIUM_REPO_CONFIGS_DIR) + "/phase4b/D.json", config,
                           err));
    config.run.seed = 3;
    config.run.steps = 3'000;
    const er::BuildInfo build{"commit", "0.1.0"};

    std::ostringstream plain_summary;
    std::ostringstream logged_summary;
    const auto plain =
        er::runSeed(config, er::LogMode::Full, dir.path() / "plain", plain_summary, "summary.csv",
                    build, err);
    const auto logged =
        er::runSeed(config, er::LogMode::Full, dir.path() / "logged", logged_summary,
                    "summary.csv", build, err, /*quote_log=*/true);
    REQUIRE(plain.io_ok);
    REQUIRE(logged.io_ok);

    CHECK(logged_summary.str() == plain_summary.str());
    const auto before = equilibrium::test::snapshotDir(dir.path() / "plain");
    auto after = equilibrium::test::snapshotDir(dir.path() / "logged");
    REQUIRE(after.contains("quotes.csv"));
    const std::string quotes = after.at("quotes.csv");
    after.erase("quotes.csv");
    CHECK(after == before);
    CHECK(before.at("run_meta.json").find("\"dealers\"") != std::string::npos);
    // D has one dealer, at seat 4: one row per step.
    CHECK(quotes.find("\n3000,5,") != std::string::npos);
    CHECK(std::count(quotes.begin(), quotes.end(), '\n') == 3'001);
}
