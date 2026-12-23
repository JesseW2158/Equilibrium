#include "equilibrium/agents/competitive_dealer.hpp"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <vector>

#include "equilibrium/agent.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/dealer/quote_builder.hpp"
#include "equilibrium/dealer/quote_params.hpp"
#include "equilibrium/order_book.hpp"
#include "equilibrium/types.hpp"

namespace equilibrium {

double quantile(const std::vector<double>& samples, double p) {
    if (samples.empty()) {
        return 0.0;
    }
    std::vector<double> sorted = samples;
    std::sort(sorted.begin(), sorted.end());
    const double clamped = std::clamp(p, 0.0, 1.0);
    const double position = clamped * static_cast<double>(sorted.size() - 1);
    const auto low = static_cast<std::size_t>(std::floor(position));
    const auto high = static_cast<std::size_t>(std::ceil(position));
    const double fraction = position - static_cast<double>(low);
    return sorted[low] + fraction * (sorted[high] - sorted[low]);
}

namespace {

QuoteConstants constantsOf(const CompetitiveDealerConfig& config) {
    QuoteConstants c;
    c.quote_qty = config.quote_qty;
    c.gamma = config.gamma;
    c.h = static_cast<double>(config.horizon_steps);
    c.default_markup = config.default_markup_ticks;
    c.inventory_limit = config.inventory_limit_shares;
    return c;
}

QuoteParams paramsOf(const CompetitiveDealerConfig& config) {
    QuoteParams p;
    p.placement = config.placement;
    p.skew_multiplier = config.skew_multiplier;
    p.floor_multiplier = config.floor_multiplier;
    return p;
}

}  // namespace

bool DealerDiagnostics::estimatorsConsistent() const noexcept {
    return ofi_consistent && volatility_consistent && adverse_selection_consistent &&
           policy_consistent;
}

CompetitiveDealer::CompetitiveDealer(const CompetitiveDealerConfig& config, double opening_price)
    : config_(config),
      params_(paramsOf(config)),
      builder_(constantsOf(config)),
      policy_(config, opening_price) {}

AgentAction CompetitiveDealer::act(const BookView& view) {
    AgentAction action;

    // Cancel everything it has resting, then re-quote.
    const auto own = view.ownOrders();
    action.cancels.reserve(own.size());
    for (const RestingOrder& order : own) {
        action.cancels.push_back(order.id);
    }

    const QuoteInputs inputs = policy_.inputs(view, inventory_);
    const Quote quote = builder_.build(inputs, params_);
    if (quote.bid) {
        action.orders.push_back(
            OrderRequest{Side::Buy, OrderType::Limit, quote.bid->price, quote.bid->qty});
    }
    if (quote.ask) {
        action.orders.push_back(
            OrderRequest{Side::Sell, OrderType::Limit, quote.ask->price, quote.ask->qty});
    }
    record(view, inputs, quote);
    return action;
}

void CompetitiveDealer::onFill(const Fill& fill) {
    inventory_ += fill.side == Side::Buy ? fill.qty : -fill.qty;
}

bool CompetitiveDealer::smallRival(const BookView& view, Side side, Price rival) const {
    // The view's depth includes the dealer's own resting orders, which are still there at
    // act time. Levels better than the best rival price hold only its own orders, at most
    // one per own order on this side, so that many plus one levels reach the rival's.
    const auto own = view.ownOrders();
    std::size_t own_on_side = 0;
    Qty own_at_rival = 0;
    for (const RestingOrder& order : own) {
        if (order.side != side) {
            continue;
        }
        ++own_on_side;
        if (order.price == rival) {
            own_at_rival += order.remaining;
        }
    }
    for (const LevelSummary& level : view.depth(side, own_on_side + 1)) {
        if (level.price == rival) {
            return level.qty - own_at_rival < config_.quote_qty;
        }
    }
    return false;  // not found: nothing to count
}

void CompetitiveDealer::record(const BookView& view, const QuoteInputs& in, const Quote& quote) {
    ++steps_acted_;
    if (quote.bid || quote.ask) {
        ++steps_quoted_;
    }
    floor_binding_steps_ += (quote.floor_bound_bid || quote.floor_bound_ask) ? 1 : 0;
    fallback_steps_ += quote.fallback_used ? 1 : 0;
    limit_binding_steps_ += quote.limit_bound ? 1 : 0;
    fractional_shift_steps_ += quote.fractional_shift ? 1 : 0;
    builder_violations_ += quote.violation ? 1 : 0;
    sigma_sum_ += in.sigma;

    const bool small = (in.rival_bid && smallRival(view, Side::Buy, *in.rival_bid)) ||
                       (in.rival_ask && smallRival(view, Side::Sell, *in.rival_ask));
    small_rival_steps_ += small ? 1 : 0;

    // The same quantities as the builder, recomputed here from the inputs.
    const double q_lots =
        static_cast<double>(in.inventory) / static_cast<double>(config_.quote_qty);
    const double kappa = params_.skew_multiplier * config_.gamma * in.sigma * in.sigma *
                         static_cast<double>(config_.horizon_steps);
    const double flow = in.beta * in.ofi;
    const double shift = flow - kappa * q_lots;
    if (std::isfinite(kappa) && std::isfinite(shift)) {
        kappa_samples_.push_back(kappa);
        abs_shift_samples_.push_back(std::fabs(shift));
    }

    const double m0 = (in.rival_bid && in.rival_ask)
                          ? static_cast<double>(*in.rival_bid + *in.rival_ask) / 2.0
                          : in.m0_fallback;
    const double r = (m0 + flow) - kappa * q_lots;
    const double w = std::max(params_.floor_multiplier * in.a, 0.5);
    if (std::isfinite(r) && std::isfinite(w)) {
        if (quote.bid && !(static_cast<double>(quote.bid->price) <= std::floor(r - w))) {
            ++floor_violations_;
        }
        if (quote.ask && !(static_cast<double>(quote.ask->price) >= std::ceil(r + w))) {
            ++floor_violations_;
        }
    }
}

DealerDiagnostics CompetitiveDealer::diagnostics() const {
    DealerDiagnostics d;
    d.steps_acted = steps_acted_;
    d.steps_quoted = steps_quoted_;
    d.floor_violations = floor_violations_;
    d.floor_binding_steps = floor_binding_steps_;
    d.fallback_steps = fallback_steps_;
    d.limit_binding_steps = limit_binding_steps_;
    d.fractional_shift_steps = fractional_shift_steps_;
    d.small_rival_steps = small_rival_steps_;
    if (steps_acted_ > 0) {
        const auto n = static_cast<double>(steps_acted_);
        d.floor_binding_share = static_cast<double>(floor_binding_steps_) / n;
        d.fallback_share = static_cast<double>(fallback_steps_) / n;
        d.limit_binding_share = static_cast<double>(limit_binding_steps_) / n;
        d.fractional_shift_share = static_cast<double>(fractional_shift_steps_) / n;
        d.small_rival_share = static_cast<double>(small_rival_steps_) / n;
        d.sigma_mean = sigma_sum_ / n;
    }
    d.kappa_samples = kappa_samples_;
    d.abs_shift_samples = abs_shift_samples_;
    d.raw_markout_mean_after_burnin = policy_.adverseSelection().burnInMean();
    d.ofi_consistent = policy_.orderFlow().consistent();
    d.volatility_consistent = policy_.volatility().consistent();
    d.adverse_selection_consistent = policy_.adverseSelection().consistent();
    d.policy_consistent = policy_.feedingConsistent();
    d.builder_violations = builder_violations_;
    return d;
}

}  // namespace equilibrium
