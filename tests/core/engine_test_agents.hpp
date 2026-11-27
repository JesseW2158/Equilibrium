#pragma once
// Shared helpers for the engine tests: a scripted agent that implements Agent directly
// and records what it saw, a sink that copies every snapshot, a config builder with
// every market and noise value spelt out (config.hpp: tests must not pin defaults), and
// a seat factory for test doubles. Everything is defined in-class or `inline`.

#include <catch2/catch_test_macros.hpp>

#include <cstddef>
#include <cstdint>
#include <functional>
#include <memory>
#include <optional>
#include <utility>
#include <vector>

#include "equilibrium/agent.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/engine.hpp"
#include "equilibrium/market.hpp"
#include "equilibrium/order_book.hpp"
#include "equilibrium/step_sink.hpp"
#include "equilibrium/types.hpp"

namespace equilibrium::engine_test {

// A BookView copied out (the view itself is not copyable and valid only during act).
struct SeenView {
    std::int64_t step = 0;
    AgentId self;
    BestPrices best;
    BestPrices best_excluding_self;
    double reference = 0.0;
    std::optional<Price> last_trade;
    std::vector<PublicTrade> tape;
    std::vector<RestingOrder> own;
    std::vector<double> pre_arrival_refs;
};

inline SeenView copyView(const BookView& view) {
    SeenView seen;
    seen.step = view.step();
    seen.self = view.self();
    seen.best = view.best();
    seen.best_excluding_self = view.bestExcludingSelf();
    seen.reference = view.referencePrice();
    seen.last_trade = view.lastTradePrice();
    seen.tape.assign(view.tape().begin(), view.tape().end());
    seen.own.assign(view.ownOrders().begin(), view.ownOrders().end());
    seen.pre_arrival_refs.assign(view.preArrivalReferences().begin(),
                                 view.preArrivalReferences().end());
    return seen;
}

// One entry of a log shared by several agents: who got which fill, in call order.
struct LoggedFill {
    int tag = 0;
    Fill fill;
};

// An agent driven by a function of (view, call index from 0). It records every view
// it saw (unless record_views is false: the 92,000-step test would otherwise keep
// them all) and every fill.
class ScriptedAgent final : public Agent {
public:
    using Script = std::function<AgentAction(const BookView& view, std::int64_t call)>;

    explicit ScriptedAgent(Script script = {}) : script_(std::move(script)) {}

    AgentAction act(const BookView& view) override {
        if (record_views) {
            views.push_back(copyView(view));
        }
        if (on_act) {
            on_act(view);
        }
        if (call_log != nullptr) {
            call_log->push_back(tag);
        }
        const std::int64_t call = calls++;
        return script_ ? script_(view, call) : AgentAction{};
    }

    void onFill(const Fill& fill) override {
        fills.push_back(fill);
        if (fill_log != nullptr) {
            fill_log->push_back(LoggedFill{tag, fill});
        }
    }

    bool record_views = true;
    int tag = 0;                                 // identifies this agent in the shared logs
    std::vector<int>* call_log = nullptr;        // shared: tag of each caller, in call order
    std::vector<LoggedFill>* fill_log = nullptr; // shared: every fill, in delivery order
    std::function<void(const BookView&)> on_act; // runs inside act, before the script

    std::int64_t calls = 0;
    std::vector<SeenView> views;
    std::vector<Fill> fills;

private:
    Script script_;
};

// Seats for the factory constructor. add() keeps a raw pointer so the test can read
// the agent after the engine owns it.
class SeatSet {
public:
    template <typename A>
    A* add(SeatRole role, std::unique_ptr<A> agent) {
        A* raw = agent.get();
        seats_.push_back(Seat{role, std::move(agent)});
        return raw;
    }

    // One-shot: moves the seats out the first time the engine calls it.
    SeatFactory factory() {
        auto holder = std::make_shared<std::vector<Seat>>(std::move(seats_));
        return [holder](const MarketGenerator&) { return std::move(*holder); };
    }

private:
    std::vector<Seat> seats_;
};

// A copy of one StepSnapshot, comparable field by field.
struct RecordedStep {
    std::int64_t step = 0;
    double fundamental = 0.0;
    Regime regime = Regime::Quiet;
    std::optional<Price> best_bid;
    std::optional<Price> best_ask;
    double reference_price = 0.0;
    double pre_arrival_ref = 0.0;
    Qty bid_depth = 0;
    Qty ask_depth = 0;
    std::int64_t trades = 0;
    Qty volume = 0;
    std::vector<AgentState> agents;
    std::vector<TradeRecord> trade_records;
    std::vector<ParentRecord> parent_records;

    bool operator==(const RecordedStep&) const = default;
};

class RecordingSink final : public StepSink {
public:
    void onStep(const StepSnapshot& snapshot) override {
        RecordedStep copy;
        copy.step = snapshot.step;
        copy.fundamental = snapshot.fundamental;
        copy.regime = snapshot.regime;
        copy.best_bid = snapshot.best_bid;
        copy.best_ask = snapshot.best_ask;
        copy.reference_price = snapshot.reference_price;
        copy.pre_arrival_ref = snapshot.pre_arrival_ref;
        copy.bid_depth = snapshot.bid_depth;
        copy.ask_depth = snapshot.ask_depth;
        copy.trades = snapshot.trades;
        copy.volume = snapshot.volume;
        copy.agents.assign(snapshot.agents.begin(), snapshot.agents.end());
        copy.trade_records.assign(snapshot.trade_records.begin(), snapshot.trade_records.end());
        copy.parent_records.assign(snapshot.parent_records.begin(), snapshot.parent_records.end());
        steps.push_back(std::move(copy));
    }

    std::vector<RecordedStep> steps;
};

// A valid config with every market and noise value written out; no seats. Callers
// change what they need and add seats.
inline Config makeConfig(std::uint64_t seed, std::int64_t steps) {
    Config config;
    config.run.seed = seed;
    config.run.steps = steps;
    config.market.opening_price_ticks = 10'000;
    config.market.drift_per_step = 0.0;
    config.market.sigma_quiet = 0.0002;
    config.market.sigma_stressed = 0.0010;
    config.market.p_quiet_to_stressed = 0.005;
    config.market.p_stressed_to_quiet = 0.02;
    config.noise.arrival_rate = 3.0;
    config.noise.p_market = 0.3;
    config.noise.offset_mean_ticks = 4.0;
    config.noise.size_log_mu = 2.3;
    config.noise.size_log_sigma = 0.5;
    config.noise.max_order_qty = 1'000;
    config.noise.lifetime_mean_steps = 20.0;
    REQUIRE(validate(config).empty());
    return config;
}

inline void addInformed(Config& config, const InformedTraderConfig& seat) {
    config.seats.push_back(seat);
}

inline void addInstitutional(Config& config, const InstitutionalTraderConfig& seat) {
    config.seats.push_back(seat);
}

inline void addFixedMaker(Config& config, std::int64_t half_spread, std::int64_t quote_qty = 10) {
    config.seats.push_back(FixedSpreadMakerConfig{half_spread, quote_qty});
}

// An action with one order.
inline AgentAction oneOrder(Side side, OrderType type, Price price, Qty qty) {
    AgentAction action;
    action.orders.push_back(OrderRequest{side, type, price, qty});
    return action;
}

}  // namespace equilibrium::engine_test
