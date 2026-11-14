#pragma once
// The fixed-spread market maker (the brief's naive maker). See spec 4.6.

#include <optional>

#include "equilibrium/agent.hpp"
#include "equilibrium/config.hpp"

namespace equilibrium {

// Every step: cancels all its resting orders and posts one bid and one ask of
// quote_qty shares, half_spread_ticks either side of a centre c.
//
// Centre, first that exists:
//   1. the mid of bestExcludingSelf(), if both sides exist;
//   2. lastTradePrice();
//   3. the centre it used in its previous step;
//   4. referencePrice() (only on the first step, when 1-3 are all missing).
// Prices, rounded away from the touch (ADR-001), with h = half_spread_ticks:
//   bid = floor(c - h), ask = ceil(c + h).
// Post-only clamp against the rivals' best (ADR-007's formulas), because the
// fallback centres can lie beyond a one-sided book:
//   bid = min(bid, rival_ask - 1) if a rival ask exists;
//   ask = max(ask, rival_bid + 1) if a rival bid exists.
// Since h >= 1, bid < ask always. A side whose price falls outside
// [kMinPriceTicks, kMaxPriceTicks] is not quoted that step.
// Its own orders are cancelled before the new ones are submitted, and the clamp
// uses rivals only, so its orders never trade on arrival and never trigger
// self-trade prevention; the engine counts any that do (EngineStats).
class FixedSpreadMaker final : public Agent {
public:
    // Precondition: config passed validate().
    explicit FixedSpreadMaker(const FixedSpreadMakerConfig& config);

    [[nodiscard]] AgentAction act(const BookView& view) override;
    void onFill(const Fill& fill) override;  // no state to update

private:
    FixedSpreadMakerConfig config_;
    std::optional<double> previous_centre_;
};

}  // namespace equilibrium
