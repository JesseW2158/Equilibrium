#include "equilibrium/engine.hpp"

#include <catch2/catch_test_macros.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <map>
#include <memory>
#include <utility>
#include <vector>

#include "engine_test_agents.hpp"
#include "equilibrium/agent.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/rng.hpp"
#include "equilibrium/types.hpp"

// Phase 3 in the engine: informed and institutional seats next to a maker and the noise
// flow. Conservation and the counters first, then the parent-record plumbing (every seat
// is drained every step, the engine sets the AgentId), then the common-random-numbers
// property under a swap of two seats of different types. Seeds are small arbitrary
// numbers, never evaluation seeds (ADR-006).

namespace et = equilibrium::engine_test;
using equilibrium::Agent;
using equilibrium::AgentAction;
using equilibrium::AgentId;
using equilibrium::BookView;
using equilibrium::Config;
using equilibrium::EngineStatus;
using equilibrium::Fill;
using equilibrium::InformedTraderConfig;
using equilibrium::InstitutionalTraderConfig;
using equilibrium::ParentRecord;
using equilibrium::Rng;
using equilibrium::Seat;
using equilibrium::SeatRole;
using equilibrium::Side;
using equilibrium::SimulationEngine;
using equilibrium::Stream;

namespace {

InformedTraderConfig informed(double entry, double exit, std::int64_t cap, std::int64_t qty,
                              std::int64_t lag) {
    InformedTraderConfig c;
    c.entry_threshold_ticks = entry;
    c.exit_threshold_ticks = exit;
    c.inventory_cap = cap;
    c.order_qty = qty;
    c.lag_steps = lag;
    return c;
}

InstitutionalTraderConfig institutional(std::int64_t parent, std::int64_t duration,
                                        std::int64_t slices, std::int64_t gap, double offset) {
    InstitutionalTraderConfig c;
    c.parent_qty = parent;
    c.duration_steps = duration;
    c.slices = slices;
    c.gap_steps = gap;
    c.limit_offset_ticks = offset;
    return c;
}

// The (start, end) of every parent of `c` that is complete within `steps` steps.
std::vector<std::pair<std::int64_t, std::int64_t>> completedParents(
    const InstitutionalTraderConfig& c, std::int64_t steps) {
    std::vector<std::pair<std::int64_t, std::int64_t>> parents;
    for (std::int64_t start = c.gap_steps + 1; start + c.duration_steps - 1 <= steps;
         start += c.duration_steps + c.gap_steps) {
        parents.emplace_back(start, start + c.duration_steps - 1);
    }
    return parents;
}

std::vector<ParentRecord> recordsOf(const std::vector<et::RecordedStep>& steps,
                                    std::uint32_t agent) {
    std::vector<ParentRecord> records;
    for (const et::RecordedStep& step : steps) {
        for (const ParentRecord& record : step.parent_records) {
            if (record.agent.value == agent) {
                records.push_back(record);
            }
        }
    }
    return records;
}

}  // namespace

TEST_CASE("engine: informed + institutional + maker + noise conserve and stay clean",
          "[engine][traders]") {
    constexpr std::int64_t kSteps = 3000;
    constexpr std::int64_t kCap = 150;
    constexpr double kEntry = 3.0;
    constexpr double kExit = 1.0;
    Config config = et::makeConfig(71, kSteps);
    et::addFixedMaker(config, 2, 10);                                  // AgentId 1
    et::addInformed(config, informed(kEntry, kExit, kCap, 20, 0));     // AgentId 2
    const InstitutionalTraderConfig inst = institutional(300, 60, 6, 100, 2.0);
    et::addInstitutional(config, inst);                                // AgentId 3
    REQUIRE(equilibrium::validate(config).empty());

    et::RecordingSink sink;
    SimulationEngine engine(config, &sink);
    REQUIRE(engine.run(kSteps) == EngineStatus::Running);

    CHECK(engine.invariantViolation().empty());
    CHECK(engine.stats().maker_marketable == 0);
    CHECK(engine.stats().rejected_orders == 0);
    CHECK(engine.stats().rejected_cancels == 0);
    CHECK(engine.stats().trades > 0);
    REQUIRE(sink.steps.size() == static_cast<std::size_t>(kSteps));

    // Both traders traded, and the ledger conserves at every step.
    const auto& last = sink.steps.back().agents;
    REQUIRE(last.size() == 4);
    CHECK(last[2].fills > 0);
    CHECK(last[3].fills > 0);
    for (const et::RecordedStep& step : sink.steps) {
        std::int64_t inventory = 0;
        std::int64_t cash = 0;
        for (const auto& agent : step.agents) {
            inventory += agent.inventory;
            cash += agent.cash;
        }
        REQUIRE(inventory == 0);
        REQUIRE(cash == 0);
        // The informed trader's inventory never leaves [-cap, cap].
        REQUIRE(step.agents[2].inventory <= kCap);
        REQUIRE(step.agents[2].inventory >= -kCap);
    }

    // No informed fill is ever inside its thresholds (lag 0: V is this step's value):
    // a buy at or below V + exit, a sell at or above V - exit, and entries (the bulk) are
    // at or below V - entry / at or above V + entry.
    std::int64_t informed_trades = 0;
    std::int64_t entry_priced = 0;
    for (const et::RecordedStep& step : sink.steps) {
        for (const equilibrium::TradeRecord& trade : step.trade_records) {
            if (trade.incoming_agent.value != 2) {
                continue;
            }
            ++informed_trades;
            const auto price = static_cast<double>(trade.price);
            if (trade.aggressor == Side::Buy) {
                REQUIRE(price <= step.fundamental + kExit);
                entry_priced += price <= step.fundamental - kEntry ? 1 : 0;
            } else {
                REQUIRE(price >= step.fundamental - kExit);
                entry_priced += price >= step.fundamental + kEntry ? 1 : 0;
            }
        }
    }
    CHECK(informed_trades > 20);
    CHECK(entry_priced > 0);

    // Parent records: one per completed parent, at the scheduled steps, with the seat's id.
    const std::vector<ParentRecord> records = recordsOf(sink.steps, 3);
    const auto parents = completedParents(inst, kSteps);
    REQUIRE(records.size() == parents.size());
    REQUIRE(records.size() > 10);
    std::int64_t fills_seen = 0;
    for (std::size_t p = 0; p < records.size(); ++p) {
        CHECK(records[p].start_step == parents[p].first);
        CHECK(records[p].end_step == parents[p].second);
        CHECK(records[p].parent_qty == 300);
        CHECK(records[p].filled_qty >= 0);
        CHECK(records[p].filled_qty <= 300);
        CHECK((records[p].filled_qty > 0) == (records[p].filled_notional > 0));
        CHECK(records[p].arrival_reference > 0.0);
        fills_seen += records[p].filled_qty;
    }
    CHECK(fills_seen > 0);
    // A record is delivered in the snapshot of its own end step.
    for (const et::RecordedStep& step : sink.steps) {
        for (const ParentRecord& record : step.parent_records) {
            CHECK(record.end_step == step.step);
        }
    }
}

namespace {

// Wraps a real informed trader and records, per order it sends, the size, the acceptable
// depth D it was sized against (read here from the same public view) and the quantity
// filled for it (onFill calls after that act, before the next one).
class ParticipationProbe final : public Agent {
public:
    struct Sent {
        equilibrium::Qty qty = 0;
        equilibrium::Qty depth = 0;
        equilibrium::Qty filled = 0;
    };

    explicit ParticipationProbe(std::unique_ptr<Agent> inner) : inner_(std::move(inner)) {}

    AgentAction act(const BookView& view) override {
        AgentAction action = inner_->act(view);
        for (const equilibrium::OrderRequest& order : action.orders) {
            Sent sent;
            sent.qty = order.qty;
            for (const equilibrium::LevelSummary& level :
                 view.depth(equilibrium::opposite(order.side),
                            std::numeric_limits<std::size_t>::max())) {
                const bool acceptable =
                    order.side == Side::Buy ? level.price <= order.price : level.price >= order.price;
                if (!acceptable) {
                    break;
                }
                sent.depth += level.qty;
            }
            sent_.push_back(sent);
        }
        return action;
    }
    void onFill(const Fill& fill) override {
        inner_->onFill(fill);
        if (!sent_.empty()) {
            sent_.back().filled += fill.qty;
        }
    }

    [[nodiscard]] const std::vector<Sent>& sent() const { return sent_; }

private:
    std::unique_ptr<Agent> inner_;
    std::vector<Sent> sent_;
};

}  // namespace

TEST_CASE("engine: with max_participation < 1 every informed IOC fills in full and leaves depth",
          "[engine][traders][participation]") {
    constexpr std::int64_t kSteps = 3000;
    Config config = et::makeConfig(75, kSteps);
    et::addFixedMaker(config, 2, 10);  // AgentId 1
    for (const std::int64_t lag : {0, 3, 6}) {
        InformedTraderConfig seat = informed(1.5, 0.5, 150, 20, lag);
        seat.max_participation = 0.5;
        et::addInformed(config, seat);  // AgentIds 2, 3, 4
    }
    REQUIRE(equilibrium::validate(config).empty());

    std::vector<ParticipationProbe*> probes;
    const equilibrium::SeatFactory factory = [&](const equilibrium::MarketGenerator& market) {
        std::vector<Seat> seats = equilibrium::makeSeats(config, market);
        for (std::size_t i = 1; i < seats.size(); ++i) {
            auto probe = std::make_unique<ParticipationProbe>(std::move(seats[i].agent));
            probes.push_back(probe.get());
            seats[i].agent = std::move(probe);
        }
        return seats;
    };
    SimulationEngine engine(config, factory);
    REQUIRE(engine.run(kSteps) == EngineStatus::Running);
    CHECK(engine.invariantViolation().empty());
    CHECK(engine.stats().rejected_orders == 0);

    REQUIRE(probes.size() == 3);
    std::size_t orders = 0;
    for (const ParticipationProbe* probe : probes) {
        for (const ParticipationProbe::Sent& sent : probe->sent()) {
            ++orders;
            REQUIRE(sent.qty >= 1);
            REQUIRE(sent.qty < sent.depth);        // at least one share is left
            REQUIRE(sent.filled == sent.qty);      // the IOC filled in full
        }
    }
    CHECK(orders > 100);  // not vacuous
}

TEST_CASE("engine: makeSeats gives each informed seat its own configured lag",
          "[engine][traders][lag]") {
    // V drifts up 5 ticks a step while the book's reference price stays near the opening
    // price (nothing here pulls it up quickly). A seat enters when |s - r| > entry, with s
    // its own signal. The lag-0 seat has s = V_t and starts trading within a few steps;
    // the lag-20 seat has s = V_max(0, t - 20) = V_0 for t <= 20, which is inside the entry
    // threshold, so it must not trade until step 21. If makeSeats built every oracle with
    // lag 0, both seats would start together.
    constexpr std::int64_t kSteps = 300;
    constexpr std::int64_t kLag = 20;
    constexpr double kEntry = 10.0;
    Config config = et::makeConfig(77, kSteps);
    config.market.drift_per_step = 0.0005;
    et::addFixedMaker(config, 2, 10);                                          // AgentId 1
    et::addInformed(config, informed(kEntry, 0.0, 1'000'000, 20, 0));          // AgentId 2
    et::addInformed(config, informed(kEntry, 0.0, 1'000'000, 20, kLag));       // AgentId 3
    REQUIRE(equilibrium::validate(config).empty());

    et::RecordingSink sink;
    SimulationEngine engine(config, &sink);
    REQUIRE(engine.run(kSteps) == EngineStatus::Running);
    REQUIRE(sink.steps.size() == static_cast<std::size_t>(kSteps));

    std::int64_t first_current = 0;  // first step with a fill by the lag-0 seat; 0 = none
    std::int64_t first_lagged = 0;   // the same for the lag-20 seat
    for (const et::RecordedStep& step : sink.steps) {
        for (const equilibrium::TradeRecord& trade : step.trade_records) {
            if (trade.incoming_agent.value == 2 && first_current == 0) {
                first_current = step.step;
            }
            if (trade.incoming_agent.value == 3 && first_lagged == 0) {
                first_lagged = step.step;
            }
        }
    }
    REQUIRE(first_current > 0);
    REQUIRE(first_lagged > 0);
    CHECK(first_current <= 10);       // V_t has left the entry band within a few steps
    CHECK(first_lagged > kLag);       // V_0 is inside it for the first kLag steps
}

TEST_CASE("engine: a run with informed and institutional seats is deterministic",
          "[engine][traders]") {
    const auto run = [] {
        Config config = et::makeConfig(72, 800);
        et::addFixedMaker(config, 2, 10);
        et::addInformed(config, informed(2.0, 0.5, 100, 15, 5));
        et::addInstitutional(config, institutional(200, 40, 4, 60, 1.5));
        et::RecordingSink sink;
        SimulationEngine engine(config, &sink);
        REQUIRE(engine.run(800) == EngineStatus::Running);
        return sink.steps;
    };
    const auto a = run();
    const auto b = run();
    CHECK(a == b);
}

namespace {

// Reports scripted parent records and counts its drains.
class ParentEmitter final : public Agent {
public:
    explicit ParentEmitter(std::map<std::int64_t, std::vector<ParentRecord>> script)
        : script_(std::move(script)) {}

    AgentAction act(const BookView& view) override {
        step_ = view.step();
        return {};
    }
    void onFill(const Fill&) override {}
    void drainParentRecords(std::vector<ParentRecord>& out) override {
        ++drains;
        const auto it = script_.find(step_);
        if (it != script_.end()) {
            out.insert(out.end(), it->second.begin(), it->second.end());
        }
    }

    std::int64_t drains = 0;

private:
    std::map<std::int64_t, std::vector<ParentRecord>> script_;
    std::int64_t step_ = 0;
};

ParentRecord record(std::int64_t start, std::int64_t end, equilibrium::Qty filled) {
    ParentRecord r;
    r.agent = AgentId{99};  // a wrong id: the engine must overwrite it
    r.start_step = start;
    r.end_step = end;
    r.side = Side::Sell;
    r.parent_qty = 100;
    r.filled_qty = filled;
    r.filled_notional = filled * 10'000;
    r.arrival_reference = 10'000.5;
    return r;
}

}  // namespace

TEST_CASE("engine: every seat is drained once per step and the engine attaches the AgentId",
          "[engine][traders]") {
    Config config = et::makeConfig(73, 10);
    et::SeatSet seats;
    // A Maker-role seat and two Trader-role seats; all three report.
    auto* maker = seats.add(SeatRole::Maker,
                            std::make_unique<ParentEmitter>(std::map<std::int64_t, std::vector<ParentRecord>>{
                                {3, {record(1, 3, 40)}}}));
    auto* trader_a = seats.add(
        SeatRole::Trader,
        std::make_unique<ParentEmitter>(std::map<std::int64_t, std::vector<ParentRecord>>{
            {3, {record(2, 3, 50), record(1, 3, 60)}}, {5, {record(4, 5, 70)}}}));
    auto* trader_b = seats.add(
        SeatRole::Trader,
        std::make_unique<ParentEmitter>(std::map<std::int64_t, std::vector<ParentRecord>>{
            {3, {record(3, 3, 80)}}}));

    et::RecordingSink sink;
    SimulationEngine engine(config, seats.factory(), &sink);
    REQUIRE(engine.run(10) == EngineStatus::Running);

    CHECK(maker->drains == 10);
    CHECK(trader_a->drains == 10);
    CHECK(trader_b->drains == 10);

    REQUIRE(sink.steps.size() == 10);
    for (const et::RecordedStep& step : sink.steps) {
        if (step.step == 3) {
            // Seat order: seat 0 (id 1), then seat 1 (id 2, in the order it reported), seat 2.
            REQUIRE(step.parent_records.size() == 4);
            CHECK(step.parent_records[0].agent.value == 1);
            CHECK(step.parent_records[0].filled_qty == 40);
            CHECK(step.parent_records[1].agent.value == 2);
            CHECK(step.parent_records[1].filled_qty == 50);
            CHECK(step.parent_records[2].agent.value == 2);
            CHECK(step.parent_records[2].filled_qty == 60);
            CHECK(step.parent_records[3].agent.value == 3);
            CHECK(step.parent_records[3].filled_qty == 80);
        } else if (step.step == 5) {
            REQUIRE(step.parent_records.size() == 1);
            CHECK(step.parent_records[0].agent.value == 2);
            CHECK(step.parent_records[0].filled_qty == 70);
        } else {
            CHECK(step.parent_records.empty());
        }
    }
}

TEST_CASE("engine: seats are drained even with no sink", "[engine][traders]") {
    Config config = et::makeConfig(74, 7);
    et::SeatSet seats;
    auto* trader = seats.add(SeatRole::Trader, std::make_unique<ParentEmitter>(
                                                   std::map<std::int64_t, std::vector<ParentRecord>>{}));
    SimulationEngine engine(config, seats.factory());
    REQUIRE(engine.run(7) == EngineStatus::Running);
    CHECK(trader->drains == 7);
}

namespace {

// Keeps what it is handed, deletes it (as an agent with the engine's own vector could) and
// appends one record of its own.
class ParentSnoop final : public Agent {
public:
    AgentAction act(const BookView&) override { return {}; }
    void onFill(const Fill&) override {}
    void drainParentRecords(std::vector<ParentRecord>& out) override {
        handed.insert(handed.end(), out.begin(), out.end());
        out.clear();
        out.push_back(record(1, 1, ++drains));
    }

    std::vector<ParentRecord> handed;
    equilibrium::Qty drains = 0;
};

}  // namespace

TEST_CASE("engine: a seat is handed only an empty record vector of its own",
          "[engine][traders]") {
    Config config = et::makeConfig(73, 3);
    et::SeatSet seats;
    std::vector<ParentSnoop*> snoops;
    for (const SeatRole role : {SeatRole::Maker, SeatRole::Trader, SeatRole::Trader}) {
        snoops.push_back(seats.add(role, std::make_unique<ParentSnoop>()));
    }
    et::RecordingSink sink;
    SimulationEngine engine(config, seats.factory(), &sink);
    REQUIRE(engine.run(3) == EngineStatus::Running);

    // Information boundary: no seat ever sees another seat's records.
    for (const ParentSnoop* snoop : snoops) {
        CHECK(snoop->handed.empty());
    }
    // ... and none can delete them: every record reaches the sink, in seat order.
    REQUIRE(sink.steps.size() == 3);
    for (const et::RecordedStep& step : sink.steps) {
        REQUIRE(step.parent_records.size() == 3);
        for (std::size_t i = 0; i < 3; ++i) {
            CHECK(step.parent_records[i].agent.value == i + 1);
            CHECK(step.parent_records[i].filled_qty == step.step);
        }
    }
}

// ---- common random numbers under a swap of two seats of different types --------------

namespace {

struct Call {
    std::int64_t step = 0;
    int tag = 0;
    std::int64_t noise_before = 0;  // noise slots played before this call (traders only)

    bool operator==(const Call&) const = default;
};

struct Shared {
    std::vector<Call> maker_calls;
    std::vector<Call> trader_calls;
    std::int64_t agent_orders = 0;
    const SimulationEngine* engine = nullptr;
};

// Wraps any real agent: logs each call, counts its orders, forwards everything.
class Logging final : public Agent {
public:
    Logging(std::unique_ptr<Agent> inner, SeatRole role, int tag, Shared* shared)
        : inner_(std::move(inner)), role_(role), tag_(tag), shared_(shared) {}

    AgentAction act(const BookView& view) override {
        if (role_ == SeatRole::Maker) {
            shared_->maker_calls.push_back(Call{view.step(), tag_, 0});
        } else {
            const equilibrium::EngineStats& stats = shared_->engine->stats();
            const std::int64_t noise_before = stats.orders_submitted + stats.noise_dropped_price -
                                              shared_->agent_orders;
            shared_->trader_calls.push_back(Call{view.step(), tag_, noise_before});
        }
        AgentAction action = inner_->act(view);
        shared_->agent_orders += static_cast<std::int64_t>(action.orders.size());
        return action;
    }
    void onFill(const Fill& fill) override { inner_->onFill(fill); }
    void drainParentRecords(std::vector<ParentRecord>& out) override {
        inner_->drainParentRecords(out);
    }

private:
    std::unique_ptr<Agent> inner_;
    SeatRole role_;
    int tag_;
    Shared* shared_;
};

struct SwapRun {
    std::vector<double> fundamental;
    std::vector<Call> maker_calls;
    std::vector<Call> trader_calls;
    equilibrium::EngineStats stats;
    std::vector<et::RecordedStep> steps;
};

// seats: 0 maker, then the three trader configs in the given order.
SwapRun runSeats(const std::vector<equilibrium::SeatConfig>& traders, std::uint64_t seed,
                 std::int64_t steps) {
    Config config = et::makeConfig(seed, steps);
    et::addFixedMaker(config, 2, 10);
    for (const auto& seat : traders) {
        config.seats.push_back(seat);
    }
    REQUIRE(equilibrium::validate(config).empty());

    Shared shared;
    const equilibrium::SeatFactory factory = [&](const equilibrium::MarketGenerator& market) {
        std::vector<Seat> built = equilibrium::makeSeats(config, market);
        std::vector<Seat> wrapped;
        int tag = 0;
        for (Seat& seat : built) {
            const SeatRole role = seat.role;
            wrapped.push_back(
                Seat{role, std::make_unique<Logging>(std::move(seat.agent), role, tag++, &shared)});
        }
        return wrapped;
    };

    et::RecordingSink sink;
    SimulationEngine engine(config, factory, &sink);
    shared.engine = &engine;
    REQUIRE(engine.run(steps) == EngineStatus::Running);
    REQUIRE(engine.invariantViolation().empty());

    SwapRun result;
    for (const et::RecordedStep& step : sink.steps) {
        result.fundamental.push_back(step.fundamental);
    }
    result.maker_calls = std::move(shared.maker_calls);
    result.trader_calls = std::move(shared.trader_calls);
    result.stats = engine.stats();
    result.steps = std::move(sink.steps);
    return result;
}

std::vector<Side> sidesOf(const std::vector<ParentRecord>& records) {
    std::vector<Side> sides;
    for (const ParentRecord& r : records) {
        sides.push_back(r.side);
    }
    return sides;
}

std::vector<Side> coinSequence(std::uint64_t seed, std::uint64_t seat_index, std::size_t n) {
    Rng rng = Rng::forStream(seed, Stream::Institutional, seat_index);
    std::vector<Side> sides;
    for (std::size_t i = 0; i < n; ++i) {
        sides.push_back(rng.bernoulli(0.5) ? Side::Buy : Side::Sell);
    }
    return sides;
}

}  // namespace

// Threshold fixed before the first run. Swapping the informed seat with an institutional
// seat (the maker and the third trader stay put) must leave exactly equal: the fundamental
// path, the noise count, the maker-phase call order, the arrival-slot order together with
// each slot's position among the noise slots, and the untouched seat's parents (start,
// end, side). Each institutional seat's sides must equal the coins of ITS OWN seat-index
// stream, so a stream is keyed by seat index and not by a count of institutional seats
// (ADR-004). The runs must really differ (different trades), so equality is not the result
// of two identical runs.
TEST_CASE("engine: swapping an informed and an institutional seat leaves every other draw "
          "unchanged",
          "[engine][crn][traders]") {
    constexpr std::int64_t kSteps = 2500;
    constexpr std::uint64_t kSeed = 81;
    const InformedTraderConfig inf = informed(2.0, 0.5, 120, 15, 3);
    const InstitutionalTraderConfig mid = institutional(240, 40, 4, 40, 2.0);
    const InstitutionalTraderConfig last = institutional(150, 30, 3, 70, 1.5);

    // Seats: 0 maker, 1..3 traders. A: informed at 1, `mid` at 2. B: swapped.
    const SwapRun a = runSeats({inf, mid, last}, kSeed, kSteps);
    const SwapRun b = runSeats({mid, inf, last}, kSeed, kSteps);

    INFO("trades " << a.stats.trades << " vs " << b.stats.trades);
    REQUIRE(a.stats.trades > 0);
    REQUIRE(b.stats.trades > 0);
    REQUIRE(a.stats.trades != b.stats.trades);
    REQUIRE(a.stats.maker_marketable == 0);
    REQUIRE(b.stats.maker_marketable == 0);

    const bool fundamental_same = a.fundamental == b.fundamental;
    CHECK(fundamental_same);
    CHECK(a.stats.noise_orders == b.stats.noise_orders);
    const bool maker_same = a.maker_calls == b.maker_calls;
    CHECK(maker_same);
    REQUIRE(a.trader_calls.size() == static_cast<std::size_t>(3 * kSteps));
    const bool slots_same = a.trader_calls == b.trader_calls;
    CHECK(slots_same);

    // Seat 3 (AgentId 4), the one not swapped: the same parents, the same sides.
    const std::vector<ParentRecord> last_a = recordsOf(a.steps, 4);
    const std::vector<ParentRecord> last_b = recordsOf(b.steps, 4);
    REQUIRE(last_a.size() == completedParents(last, kSteps).size());
    REQUIRE(last_a.size() > 10);
    REQUIRE(last_a.size() == last_b.size());
    for (std::size_t p = 0; p < last_a.size(); ++p) {
        CHECK(last_a[p].start_step == last_b[p].start_step);
        CHECK(last_a[p].end_step == last_b[p].end_step);
        CHECK(last_a[p].side == last_b[p].side);
    }
    CHECK(sidesOf(last_a) == coinSequence(kSeed, 3, last_a.size()));

    // The swapped institutional seat: its coins come from the stream of the seat it sits
    // in (2 in run A, 1 in run B), whatever that seat holds elsewhere.
    const std::vector<ParentRecord> mid_a = recordsOf(a.steps, 3);  // seat 2
    const std::vector<ParentRecord> mid_b = recordsOf(b.steps, 2);  // seat 1
    REQUIRE(mid_a.size() == completedParents(mid, kSteps).size());
    REQUIRE(mid_b.size() == mid_a.size());
    CHECK(sidesOf(mid_a) == coinSequence(kSeed, 2, mid_a.size()));
    CHECK(sidesOf(mid_b) == coinSequence(kSeed, 1, mid_b.size()));
    // Not vacuous: the two seats' streams really give different coins.
    CHECK(coinSequence(kSeed, 1, mid_a.size()) != coinSequence(kSeed, 2, mid_a.size()));

    // The informed seat trades in both runs, in different seats.
    CHECK(a.steps.back().agents[1].fills > 0);
    CHECK(b.steps.back().agents[2].fills > 0);
}
