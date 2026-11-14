#include "equilibrium/agents/fixed_spread_maker.hpp"

#include <algorithm>
#include <cmath>
#include <optional>

#include "equilibrium/agent.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/order_book.hpp"
#include "equilibrium/types.hpp"

namespace equilibrium {

namespace {

// A whole-number double as a Price, saturated to one tick outside the valid range
// ([kMinPriceTicks - 1, kMaxPriceTicks + 1]), so that no out-of-range double is ever
// converted. Saturating this far loses nothing: the post-only clamp only lowers a bid
// (to rival_ask - 1 <= kMaxPriceTicks - 1) and only raises an ask (to rival_bid + 1
// >= 2), so the validity of the final price is the same as if the double had been
// converted exactly.
Price saturatingPrice(double whole_ticks) {
    constexpr auto lowest = static_cast<double>(kMinPriceTicks - 1);
    constexpr auto highest = static_cast<double>(kMaxPriceTicks + 1);
    if (whole_ticks <= lowest) {
        return kMinPriceTicks - 1;
    }
    if (whole_ticks >= highest) {
        return kMaxPriceTicks + 1;
    }
    return static_cast<Price>(whole_ticks);
}

bool isValidPrice(Price price) { return price >= kMinPriceTicks && price <= kMaxPriceTicks; }

}  // namespace

FixedSpreadMaker::FixedSpreadMaker(const FixedSpreadMakerConfig& config) : config_(config) {}

AgentAction FixedSpreadMaker::act(const BookView& view) {
    AgentAction action;

    // Cancel everything it has resting, then re-quote.
    const auto own = view.ownOrders();
    action.cancels.reserve(own.size());
    for (const RestingOrder& order : own) {
        action.cancels.push_back(order.id);
    }

    // Centre: the first of the four rules that applies (header comment).
    const BestPrices rivals = view.bestExcludingSelf();
    double centre = 0.0;
    if (rivals.bid && rivals.ask) {
        // Both are integers below 2^53, so the sum and the half are exact.
        centre = static_cast<double>(*rivals.bid + *rivals.ask) / 2.0;
    } else if (const std::optional<Price> last = view.lastTradePrice()) {
        centre = static_cast<double>(*last);
    } else if (previous_centre_) {
        centre = *previous_centre_;
    } else {
        centre = view.referencePrice();
    }
    previous_centre_ = centre;

    // Round away from the touch (ADR-001): bids down, asks up.
    const auto half = static_cast<double>(config_.half_spread_ticks);
    Price bid = saturatingPrice(std::floor(centre - half));
    Price ask = saturatingPrice(std::ceil(centre + half));

    // Post-only clamp against the rivals' best (ADR-007), in integers.
    if (rivals.ask) {
        bid = std::min(bid, *rivals.ask - 1);
    }
    if (rivals.bid) {
        ask = std::max(ask, *rivals.bid + 1);
    }

    if (isValidPrice(bid)) {
        action.orders.push_back(
            OrderRequest{Side::Buy, OrderType::Limit, bid, config_.quote_qty});
    }
    if (isValidPrice(ask)) {
        action.orders.push_back(
            OrderRequest{Side::Sell, OrderType::Limit, ask, config_.quote_qty});
    }
    return action;
}

void FixedSpreadMaker::onFill(const Fill&) {}

}  // namespace equilibrium
