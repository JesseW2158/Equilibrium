// LiveSession: the snapshot the page draws (ADR-013). Plumbing seeds 1,600-1,699.
#include <catch2/catch_test_macros.hpp>

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>

#include "equilibrium/config.hpp"
#include "equilibrium/engine.hpp"
#include "equilibrium/learn/run.hpp"
#include "equilibrium_io/config_json.hpp"
#include "equilibrium_web/live_session.hpp"
#include "web_test_support.hpp"

using equilibrium::AgentId;
using equilibrium::Config;
using equilibrium::EngineStatus;
using equilibrium::Price;
using equilibrium::Qty;
using equilibrium::Side;
using equilibrium::SimulationEngine;
using equilibrium::web::kSnapshotLevels;
using equilibrium::web::kSnapshotTape;
using equilibrium::web::LiveSession;
using equilibrium::web::Snapshot;
using equilibrium::web::SnapshotLevel;

namespace {

Config demoConfig(std::uint64_t seed, std::int64_t steps) {
    const auto parsed =
        equilibrium::io::parseConfig(web_test::repoFile("configs/phase4c/FF.json"));
    REQUIRE(parsed.config);
    Config config = *parsed.config;
    config.run.seed = seed;
    config.run.steps = steps;
    return config;
}

}  // namespace

TEST_CASE("web live: the step 0 snapshot", "[web]") {
    const Config config = demoConfig(1600, 500);
    const LiveSession live(config);
    REQUIRE(live.accounts() == config.seats.size() + 1);
    const Snapshot s = live.snapshot(AgentId{2});
    CHECK(s.step == 0);
    CHECK(s.total_steps == 500);
    CHECK(s.status == EngineStatus::Running);
    CHECK_FALSE(s.diverged);
    CHECK(s.fundamental == static_cast<double>(config.market.opening_price_ticks));
    CHECK(s.reference_price == static_cast<double>(config.market.opening_price_ticks));
    CHECK(s.regime == equilibrium::Regime::Quiet);
    CHECK(s.followed == AgentId{2});
    CHECK(s.bids.empty());
    CHECK(s.asks.empty());
    CHECK(s.tape.empty());
    REQUIRE(s.agents.size() == live.accounts());
    for (std::size_t i = 0; i < s.agents.size(); ++i) {
        CHECK(s.agents[i] == equilibrium::AgentState{AgentId{static_cast<std::uint32_t>(i)}});
    }
}

TEST_CASE("web live: how advance is split does not change the run", "[web]") {
    const Config config = demoConfig(1601, 400);
    LiveSession whole(config);
    LiveSession split(config);
    whole.advance(300);
    split.advance(1);
    split.advance(0);
    split.advance(-5);
    split.advance(137);
    CHECK(split.snapshot(AgentId{5}).step == 138);
    split.advance(162);
    CHECK(whole.snapshot(AgentId{5}) == split.snapshot(AgentId{5}));

    whole.advance(1'000'000);
    CHECK(whole.snapshot(AgentId{5}).step == 400);
    split.advance(100);
    CHECK(whole.snapshot(AgentId{5}) == split.snapshot(AgentId{5}));
}

// Without informed traders nothing ties the price to a fast-moving fundamental.
TEST_CASE("web live: a price that leaves the fundamental is flagged, and stays flagged", "[web]") {
    Config config = demoConfig(1603, 2000);
    config.seats.clear();
    config.market.sigma_quiet = 0.01;
    config.market.sigma_stressed = 0.01;
    REQUIRE(equilibrium::validate(config).empty());
    LiveSession live(config);
    SimulationEngine engine(config);
    bool gone = false;
    for (int step = 0; step < 2000; ++step) {
        live.advance(1);
        REQUIRE(engine.step() == EngineStatus::Running);
        gone = gone || std::abs(engine.book().referencePrice() - engine.market().fundamental()) >
                           equilibrium::kMaxReferenceGapTicks;
        REQUIRE(live.snapshot(AgentId{0}).diverged == gone);
    }
    CHECK(gone);
}

TEST_CASE("web live: levels and followed quantity agree with the order book", "[web]") {
    const Config config = demoConfig(1602, 600);
    LiveSession live(config);
    SimulationEngine engine(config);
    std::int64_t followed_seen = 0;
    std::size_t longest_tape = 0;
    for (int chunk = 0; chunk < 20; ++chunk) {
        live.advance(30);
        REQUIRE(engine.run(30) == EngineStatus::Running);
        for (std::uint32_t agent = 0; agent < live.accounts(); ++agent) {
            const Snapshot s = live.snapshot(AgentId{agent});
            longest_tape = std::max(longest_tape, s.tape.size());
            CHECK(s.tape.size() <= kSnapshotTape);
            CHECK(std::is_sorted(s.tape.begin(), s.tape.end(), [](const auto& a, const auto& b) {
                return a.trade.seq < b.trade.seq;
            }));
            CHECK(s.reference_price == engine.book().referencePrice());
            CHECK(s.fundamental == engine.market().fundamental());
            for (const Side side : {Side::Buy, Side::Sell}) {
                const auto& levels = side == Side::Buy ? s.bids : s.asks;
                const auto depth = engine.book().depth(side, kSnapshotLevels);
                REQUIRE(levels.size() == depth.size());
                Qty followed = 0;
                for (std::size_t i = 0; i < levels.size(); ++i) {
                    CHECK(levels[i].price == depth[i].price);
                    CHECK(levels[i].qty == depth[i].qty);
                    followed += levels[i].followed_qty;
                }
                Qty resting = 0;
                for (const auto& order : engine.book().orders(side)) {
                    const bool shown = std::any_of(
                        depth.begin(), depth.end(),
                        [&order](const auto& level) { return level.price == order.price; });
                    if (shown && order.agent == AgentId{agent}) {
                        resting += order.remaining;
                    }
                }
                CHECK(followed == resting);
                followed_seen += agent != 0 && followed > 0 ? 1 : 0;
            }
        }
    }
    CHECK(followed_seen > 0);
    CHECK(longest_tape == kSnapshotTape);
}
