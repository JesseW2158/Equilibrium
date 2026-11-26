#pragma once
// The informed trader (spec 4.6, Phase 3). The only agent that may see the fundamental,
// and only through its own FundamentalOracle (ADR-003); the dependency guard allows
// equilibrium/fundamental_oracle.hpp in informed_trader.* files alone.
//
// Behaviour is specified exactly on InformedTraderConfig (config.hpp): deterministic,
// no Rng; entry on |s - r| > entry_threshold_ticks with an IOC priced
// floor(s - entry) (buy) or ceil(s + entry) (sell), so no fill is ever inside the
// entry threshold; size min(order_qty, room under inventory_cap), then, if
// max_participation < 1, min with floor(p * D) (ADR-008); unwind toward zero when
// |s - r| < exit_threshold_ticks. s is oracle.value(), r is view.referencePrice() and,
// only when max_participation < 1, D is the acceptable depth on the opposite side from
// view.depth(); all are read inside act().

#include "equilibrium/agent.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/fundamental_oracle.hpp"

namespace equilibrium {

class InformedTrader final : public Agent {
public:
    // Preconditions: config passed validate(); assert(oracle.lagSteps() ==
    // config.lag_steps), so the oracle is the one makeSeats builds from this very config.
    // The oracle is copied in (this seat's own, with its lag fixed); nothing else is
    // kept. The trader never reads config.lag_steps.
    InformedTrader(const InformedTraderConfig& config, const FundamentalOracle& oracle);

    [[nodiscard]] AgentAction act(const BookView& view) override;
    // Tracks inventory: Buy fills add qty, Sell fills subtract it.
    void onFill(const Fill& fill) override;

    [[nodiscard]] Qty inventory() const noexcept;  // for tests

private:
    InformedTraderConfig config_;
    FundamentalOracle oracle_;
    Qty inventory_ = 0;
};

}  // namespace equilibrium
