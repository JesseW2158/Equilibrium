#pragma once
// Per-step output of the engine. See spec 4.5 (step 6) and 4.10.
//
// The core does no file I/O: the CSV writers are sinks that live with the runner,
// and the browser demo will be another sink. A sink sees everything, including
// the fundamental, so no file under agents/ may include this header.

#include <cstdint>
#include <optional>
#include <span>

#include "equilibrium/agent.hpp"
#include "equilibrium/market.hpp"
#include "equilibrium/types.hpp"

namespace equilibrium {

struct AgentState {
    AgentId agent;
    Qty inventory = 0;
    Cash cash = 0;
    double pnl_mid = 0.0;   // cash + inventory * reference_price (spec 4.5: "marked to mid";
                            // the reference price is the mid whenever both sides exist)
    double pnl_fund = 0.0;  // cash + inventory * fundamental (the headline mark)
    Qty volume = 0;         // shares traded so far in the run, both sides counted once each
    std::int64_t fills = 0; // fills so far in the run

    bool operator==(const AgentState&) const = default;
};

// One trade, with both agents. For sinks only; agents see PublicTrade.
struct TradeRecord {
    std::uint64_t seq = 0;  // as on the public tape
    Price price = 0;
    Qty qty = 0;
    Side aggressor = Side::Buy;
    AgentId resting_agent;
    AgentId incoming_agent;

    bool operator==(const TradeRecord&) const = default;
};

// The state at the end of one step, after all arrivals.
struct StepSnapshot {
    std::int64_t step = 0;  // 1 for the first step
    double fundamental = 0.0;
    Regime regime = Regime::Quiet;
    std::optional<Price> best_bid;
    std::optional<Price> best_ask;
    double reference_price = 0.0;  // OrderBook::referencePrice()
    // OrderBook::referencePrice() after every maker had acted in this step and before the
    // first arrival (ADR-010 s1): the value BookView::preArrivalReferences() holds for it.
    double pre_arrival_ref = 0.0;
    Qty bid_depth = 0;             // total resting quantity on the bid side
    Qty ask_depth = 0;
    std::int64_t trades = 0;       // trades executed in this step
    Qty volume = 0;                // shares traded in this step
    // Every account in id order, the noise account (AgentId 0) first. Valid only
    // during the onStep call.
    std::span<const AgentState> agents;
    // This step's trades in execution order. Valid only during the onStep call.
    std::span<const TradeRecord> trade_records;
    // TWAP parents that closed in this step (usually empty), with `agent` set. Valid
    // only during the onStep call. Appended last so existing aggregate use is unchanged.
    std::span<const ParentRecord> parent_records;
};

class StepSink {
public:
    StepSink() = default;
    StepSink(const StepSink&) = delete;
    StepSink& operator=(const StepSink&) = delete;
    virtual ~StepSink() = default;

    // Called once at the end of every step.
    virtual void onStep(const StepSnapshot& snapshot) = 0;
};

}  // namespace equilibrium
