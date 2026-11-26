#include "equilibrium/agents/informed_trader.hpp"

#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <limits>

#include "equilibrium/agent.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/fundamental_oracle.hpp"
#include "equilibrium/order_book.hpp"
#include "equilibrium/types.hpp"

namespace equilibrium {

namespace {

// A whole-number double as a Price, or false if it lies outside the valid range. The
// range is checked on the double, before the cast, so a huge or non-finite value never
// reaches the cast (config.hpp).
bool toPrice(double whole_ticks, Price& out) {
    if (!(whole_ticks >= static_cast<double>(kMinPriceTicks) &&
          whole_ticks <= static_cast<double>(kMaxPriceTicks))) {
        return false;  // also false for NaN
    }
    out = static_cast<Price>(whole_ticks);
    return true;
}

}  // namespace

InformedTrader::InformedTrader(const InformedTraderConfig& config, const FundamentalOracle& oracle)
    : config_(config), oracle_(oracle) {
    assert(oracle.lagSteps() == config.lag_steps);
}

AgentAction InformedTrader::act(const BookView& view) {
    AgentAction action;
    const double s = oracle_.value();
    const double r = view.referencePrice();
    const double entry = config_.entry_threshold_ticks;
    const double exit = config_.exit_threshold_ticks;
    const double gap = s - r;

    Side side = Side::Buy;
    Price price = 0;
    Qty room = 0;  // the largest size allowed by the cap (entry) or by the position (unwind)
    if (gap > entry) {
        // Buy: the limit floor(s - entry) is never above s - entry.
        side = Side::Buy;
        room = config_.inventory_cap - inventory_;
        if (!toPrice(std::floor(s - entry), price)) {
            return action;
        }
    } else if (-gap > entry) {
        side = Side::Sell;
        room = config_.inventory_cap + inventory_;
        if (!toPrice(std::ceil(s + entry), price)) {
            return action;
        }
    } else if (std::fabs(gap) < exit && inventory_ != 0) {
        // Unwind toward zero, never past it, never at a price worse than s -/+ exit.
        if (inventory_ > 0) {
            side = Side::Sell;
            room = inventory_;
            if (!toPrice(std::ceil(s - exit), price)) {
                return action;
            }
        } else {
            side = Side::Buy;
            room = -inventory_;
            if (!toPrice(std::floor(s + exit), price)) {
                return action;
            }
        }
    } else {
        return action;
    }

    Qty qty = std::min(config_.order_qty, room);
    if (config_.max_participation < 1.0) {
        // ADR-008: at most floor(p * D), D = resting quantity on the opposite side at
        // prices this IOC accepts. Read best-first; once p * D >= qty the cap cannot bind.
        const double p = config_.max_participation;
        const auto wanted = static_cast<double>(qty);
        Qty depth = 0;
        for (const LevelSummary& level :
             view.depth(opposite(side), std::numeric_limits<std::size_t>::max())) {
            const bool acceptable = side == Side::Buy ? level.price <= price : level.price >= price;
            if (!acceptable) {
                break;
            }
            depth += level.qty;
            if (p * static_cast<double>(depth) >= wanted) {
                break;
            }
        }
        qty = std::min(qty, static_cast<Qty>(std::floor(p * static_cast<double>(depth))));
    }
    if (qty < kMinOrderQty) {
        return action;  // no room: no order
    }
    action.orders.push_back(OrderRequest{side, OrderType::Ioc, price, qty});
    return action;
}

void InformedTrader::onFill(const Fill& fill) {
    inventory_ += fill.side == Side::Buy ? fill.qty : -fill.qty;
}

Qty InformedTrader::inventory() const noexcept { return inventory_; }

}  // namespace equilibrium
