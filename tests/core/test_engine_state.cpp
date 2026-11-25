#include "equilibrium/engine.hpp"

#include <catch2/catch_test_macros.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <map>
#include <memory>
#include <numeric>
#include <set>
#include <vector>

#include "engine_test_agents.hpp"
#include "equilibrium/agent.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/noise_flow.hpp"
#include "equilibrium/order_book.hpp"
#include "equilibrium/rng.hpp"
#include "equilibrium/step_sink.hpp"
#include "equilibrium/types.hpp"

// Noise expiry against an independent replica of the noise stream, the contents of
// the snapshot against the engine's own book, ledger and market, and the halt on a
// ledger overflow.

namespace et = equilibrium::engine_test;
using equilibrium::AgentId;
using equilibrium::AgentState;
using equilibrium::BookView;
using equilibrium::Config;
using equilibrium::EngineStatus;
using equilibrium::kMaxOrderQty;
using equilibrium::kMaxPriceTicks;
using equilibrium::NoiseFlow;
using equilibrium::NoiseIntent;
using equilibrium::OrderId;
using equilibrium::OrderType;
using equilibrium::Price;
using equilibrium::Qty;
using equilibrium::Rng;
using equilibrium::SeatRole;
using equilibrium::Side;
using equilibrium::SimulationEngine;
using equilibrium::Stream;

namespace {

struct ExpiryResult {
    double mean_resting = 0.0;  // resting noise orders at the end of a step, averaged
    std::int64_t expired = 0;
};

// Runs a noise-only market (every order a Limit order) next to an idle maker seat and
// checks every step against a replica of the Noise and ArrivalOrder streams: the
// replica knows each noise order's lifetime and, from the arrival shuffle, its OrderId.
ExpiryResult checkExpiry(std::uint64_t seed, double lifetime_mean, std::int64_t steps) {
    Config config = et::makeConfig(seed, steps);
    config.noise.p_market = 0.0;
    config.noise.lifetime_mean_steps = lifetime_mean;

    // The idle maker sees the book at its turn: no order due in this step may remain.
    std::vector<std::vector<OrderId>> seen_at_maker_turn;
    et::SeatSet seats;
    auto* maker = seats.add(SeatRole::Maker, std::make_unique<et::ScriptedAgent>());
    maker->record_views = false;
    SimulationEngine engine(config, seats.factory());
    maker->on_act = [&](const BookView&) {
        std::vector<OrderId> ids;
        for (const Side side : {Side::Buy, Side::Sell}) {
            for (const auto& order : engine.book().orders(side)) {
                ids.push_back(order.id);
            }
        }
        seen_at_maker_turn.push_back(std::move(ids));
    };

    NoiseFlow replica(config.noise, Rng::forStream(seed, Stream::Noise));
    Rng arrival = Rng::forStream(seed, Stream::ArrivalOrder);
    std::map<std::uint64_t, std::int64_t> expiry_of;  // OrderId -> expiry step

    ExpiryResult result;
    std::set<std::uint64_t> resting_before;  // ids resting at the end of the previous step
    std::int64_t total_resting = 0;
    for (std::int64_t t = 1; t <= steps; ++t) {
        const auto base = static_cast<std::uint64_t>(engine.stats().orders_submitted);
        const std::int64_t expired_before = engine.stats().noise_expired;
        REQUIRE(engine.step() == EngineStatus::Running);
        REQUIRE(engine.stats().noise_dropped_price == 0);  // else ids would not map

        // Replica: the same intents, the same shuffle, so slot position p is OrderId
        // base + 1 + p.
        const std::vector<NoiseIntent> intents = replica.drawStep();
        std::vector<std::size_t> slots(intents.size());
        std::iota(slots.begin(), slots.end(), std::size_t{0});
        arrival.shuffle(slots);
        for (std::size_t p = 0; p < slots.size(); ++p) {
            const NoiseIntent& intent = intents[slots[p]];
            REQUIRE(!intent.market);
            expiry_of[base + 1 + p] = t + intent.lifetime_steps;
        }

        // At the maker's turn in this step nothing due in step t was left.
        REQUIRE(seen_at_maker_turn.size() == static_cast<std::size_t>(t));
        for (const OrderId id : seen_at_maker_turn.back()) {
            REQUIRE(expiry_of.at(id.value) > t);
        }

        // At the end of the step: every resting order is noise, known, and not yet due.
        std::set<std::uint64_t> resting;
        for (const Side side : {Side::Buy, Side::Sell}) {
            for (const auto& order : engine.book().orders(side)) {
                REQUIRE(order.agent == equilibrium::kNoiseAgent);
                REQUIRE(expiry_of.contains(order.id.value));
                REQUIRE(expiry_of.at(order.id.value) > t);
                resting.insert(order.id.value);
            }
        }
        // Every order that was resting at the end of the previous step and was due now
        // has been cancelled by the engine, and counted: nothing else can have removed
        // it (there are no market orders and the expiry runs before any arrival).
        std::int64_t due = 0;
        for (const std::uint64_t id : resting_before) {
            if (expiry_of.at(id) == t) {
                ++due;
                REQUIRE(!resting.contains(id));
            }
        }
        REQUIRE(engine.stats().noise_expired - expired_before == due);
        total_resting += static_cast<std::int64_t>(resting.size());
        resting_before = std::move(resting);
    }
    REQUIRE(engine.invariantViolation().empty());
    result.expired = engine.stats().noise_expired;
    result.mean_resting = static_cast<double>(total_resting) / static_cast<double>(steps);
    return result;
}

}  // namespace

// Case 9. Thresholds fixed before the first run: more than 1,000 expiries in 2,000
// steps for either lifetime (3 limit orders arrive per step, none are market orders, and
// the replica check shows the engine expires every one not filled), and mean resting
// depth of the short-lived flow below one fifth of the long-lived one (the ratio of the
// mean lifetimes, ceil(Exp(20)) against ceil(Exp(1)), is about 13).
// Note: lifetime_mean_steps = 1 gives ceil(Exp(1)), which is often 2 or more, so the
// short-lived flow does not all expire the step after it arrives; the replica knows
// each order's actual lifetime and checks that.
TEST_CASE("engine: noise orders expire exactly when their lifetime ends", "[engine]") {
    constexpr std::int64_t kSteps = 2000;
    constexpr std::int64_t kExpiryFloor = 1000;
    const ExpiryResult long_lived = checkExpiry(91, 20.0, kSteps);
    const ExpiryResult short_lived = checkExpiry(92, 1.0, kSteps);
    INFO("mean resting: long " << long_lived.mean_resting << ", short " << short_lived.mean_resting
                               << "; expired: long " << long_lived.expired << ", short "
                               << short_lived.expired);
    CHECK(long_lived.expired > kExpiryFloor);
    CHECK(short_lived.expired > kExpiryFloor);
    CHECK(short_lived.mean_resting * 5.0 < long_lived.mean_resting);
}

namespace {

// Recomputes every field of every snapshot from the engine's own state, and the
// cumulative counters from the trade records.
class CheckingSink final : public equilibrium::StepSink {
public:
    void onStep(const equilibrium::StepSnapshot& snapshot) override {
        REQUIRE(engine != nullptr);
        const SimulationEngine& e = *engine;
        ++snapshots;
        CHECK(snapshot.step == e.stepsCompleted());
        CHECK(snapshot.step == previous_step + 1);
        previous_step = snapshot.step;
        CHECK(snapshot.fundamental == e.market().fundamental());
        CHECK(snapshot.regime == e.market().regime());
        CHECK(snapshot.best_bid == e.book().bestBid());
        CHECK(snapshot.best_ask == e.book().bestAsk());
        CHECK(snapshot.reference_price == e.book().referencePrice());

        Qty bid_depth = 0;
        for (const auto& order : e.book().orders(Side::Buy)) {
            bid_depth += order.remaining;
        }
        Qty ask_depth = 0;
        for (const auto& order : e.book().orders(Side::Sell)) {
            ask_depth += order.remaining;
        }
        CHECK(snapshot.bid_depth == bid_depth);
        CHECK(snapshot.ask_depth == ask_depth);

        // Trades of this step: the engine's counter moved by exactly that many, with
        // consecutive seq numbers.
        CHECK(snapshot.trades == e.stats().trades - trades_so_far);
        CHECK(static_cast<std::int64_t>(snapshot.trade_records.size()) == snapshot.trades);
        trades_so_far = e.stats().trades;
        Qty volume = 0;
        for (const auto& record : snapshot.trade_records) {
            CHECK(record.seq == last_seq + 1);
            last_seq = record.seq;
            CHECK(record.qty >= 1);
            volume += record.qty;
            // Both sides count the trade once each (also noise against noise).
            volume_of[record.resting_agent.value] += record.qty;
            volume_of[record.incoming_agent.value] += record.qty;
            fills_of[record.resting_agent.value] += 1;
            fills_of[record.incoming_agent.value] += 1;
        }
        CHECK(snapshot.volume == volume);
        total_trades += snapshot.trades;

        // One AgentState per account, in id order, with the ledger's numbers and the
        // documented pnl formulas.
        REQUIRE(snapshot.agents.size() == e.ledger().accounts());
        for (std::size_t i = 0; i < snapshot.agents.size(); ++i) {
            const AgentState& a = snapshot.agents[i];
            const AgentId id{static_cast<std::uint32_t>(i)};
            CHECK(a.agent == id);
            CHECK(a.inventory == e.ledger().inventory(id));
            CHECK(a.cash == e.ledger().cash(id));
            const double cash = static_cast<double>(a.cash);
            const double inventory = static_cast<double>(a.inventory);
            CHECK(a.pnl_mid == cash + inventory * e.book().referencePrice());
            CHECK(a.pnl_fund == cash + inventory * e.market().fundamental());
            CHECK(a.volume == volume_of[id.value]);
            CHECK(a.fills == fills_of[id.value]);
        }
    }

    const SimulationEngine* engine = nullptr;
    std::int64_t snapshots = 0;
    std::int64_t previous_step = 0;
    std::int64_t trades_so_far = 0;
    std::int64_t total_trades = 0;
    std::uint64_t last_seq = 0;
    std::map<std::uint32_t, Qty> volume_of;
    std::map<std::uint32_t, std::int64_t> fills_of;
};

}  // namespace

// Case 10.
TEST_CASE("engine: snapshot contents match the engine's own state", "[engine]") {
    constexpr std::int64_t kSteps = 400;
    Config config = et::makeConfig(101, kSteps);
    et::addFixedMaker(config, 2, 10);
    et::addFixedMaker(config, 4, 25);

    CheckingSink sink;
    SimulationEngine engine(config, &sink);
    sink.engine = &engine;
    REQUIRE(engine.run(kSteps) == EngineStatus::Running);
    CHECK(sink.snapshots == kSteps);
    CHECK(sink.total_trades == engine.stats().trades);
    CHECK(sink.total_trades > 100);  // the checks above are not vacuous
}

// Case 11. One trade per step: the maker's sell of kMaxOrderQty at kMaxPriceTicks is
// taken whole by the trader's Ioc buy. Each trade moves
//   N = kMaxOrderQty * kMaxPriceTicks = 100,000 * 1,000,000,000 = 10^14
// from the trader's cash to the maker's. After n steps the maker's cash is n * 10^14
// and the trader's is -n * 10^14.
//   INT64_MAX = 9,223,372,036,854,775,807 = 92,233.72... * 10^14
//   |INT64_MIN| = 9,223,372,036,854,775,808 = 92,233.72... * 10^14
// so n = 92,233 fits (9,223,300,000,000,000,000) and n = 92,234 does not
// (9,223,400,000,000,000,000 > INT64_MAX). The 92,234th trade, in step 92,234, is the
// first the ledger refuses: 92,233 steps complete, 92,233 trades are booked. Inventories
// are only +-n * 10^5 and never matter.
TEST_CASE("engine: ledger overflow halts the run and keeps conservation", "[engine]") {
    constexpr Qty kNotional = kMaxOrderQty * kMaxPriceTicks;
    static_assert(kNotional == 100'000'000'000'000);
    constexpr std::int64_t kLastGoodStep = 92'233;
    static_assert(std::numeric_limits<std::int64_t>::max() / kNotional == kLastGoodStep);
    static_assert(-(std::numeric_limits<std::int64_t>::min() / kNotional) == kLastGoodStep);

    // validate() bounds the path by run.steps: 4 * 0.001 * sqrt(100,000) = 1.26 < ln 10.
    Config config = et::makeConfig(111, 100'000);
    config.noise.arrival_rate = 0.0;

    et::SeatSet seats;
    auto* maker = seats.add(
        SeatRole::Maker,
        std::make_unique<et::ScriptedAgent>([](const BookView&, std::int64_t) {
            return et::oneOrder(Side::Sell, OrderType::Limit, kMaxPriceTicks, kMaxOrderQty);
        }));
    auto* trader = seats.add(
        SeatRole::Trader,
        std::make_unique<et::ScriptedAgent>([](const BookView&, std::int64_t) {
            return et::oneOrder(Side::Buy, OrderType::Ioc, kMaxPriceTicks, kMaxOrderQty);
        }));
    maker->record_views = false;
    trader->record_views = false;

    struct CountingSink final : equilibrium::StepSink {
        void onStep(const equilibrium::StepSnapshot& snapshot) override {
            ++count;
            last_step = snapshot.step;
        }
        std::int64_t count = 0;
        std::int64_t last_step = 0;
    } sink;

    SimulationEngine engine(config, seats.factory(), &sink);
    const EngineStatus end = engine.run(100'000);
    CHECK(end == EngineStatus::LedgerOverflow);
    CHECK(engine.status() == EngineStatus::LedgerOverflow);
    CHECK(engine.stepsCompleted() == kLastGoodStep);
    CHECK(sink.count == kLastGoodStep);  // no snapshot for the overflow step
    CHECK(sink.last_step == kLastGoodStep);
    CHECK(engine.stats().trades == kLastGoodStep);  // the refused trade is not counted
    CHECK(maker->fills.size() == static_cast<std::size_t>(kLastGoodStep));
    CHECK(trader->fills.size() == static_cast<std::size_t>(kLastGoodStep));
    CHECK(maker->calls == kLastGoodStep + 1);  // both acted in the overflow step...
    CHECK(trader->calls == kLastGoodStep + 1);

    // ...and the ledger is exactly as it was before the refused trade, and conserves.
    CHECK(engine.ledger().invariantViolation().empty());
    CHECK(engine.ledger().cash(AgentId{1}) == kLastGoodStep * kNotional);
    CHECK(engine.ledger().cash(AgentId{2}) == -kLastGoodStep * kNotional);
    CHECK(engine.ledger().inventory(AgentId{1}) == -kLastGoodStep * kMaxOrderQty);
    CHECK(engine.ledger().inventory(AgentId{2}) == kLastGoodStep * kMaxOrderQty);

    // Halted: step() and run() return the status and do nothing.
    CHECK(engine.step() == EngineStatus::LedgerOverflow);
    CHECK(engine.run(5) == EngineStatus::LedgerOverflow);
    CHECK(engine.stepsCompleted() == kLastGoodStep);
    CHECK(sink.count == kLastGoodStep);
    CHECK(engine.stats().trades == kLastGoodStep);
    CHECK(maker->calls == kLastGoodStep + 1);
    CHECK(trader->calls == kLastGoodStep + 1);
    CHECK(engine.ledger().invariantViolation().empty());
}
