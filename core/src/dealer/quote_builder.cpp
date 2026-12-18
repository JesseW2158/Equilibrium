#include "equilibrium/dealer/quote_builder.hpp"

#include <algorithm>
#include <cmath>
#include <optional>

#include "equilibrium/dealer/quote_params.hpp"
#include "equilibrium/types.hpp"

namespace equilibrium {

namespace {

// Same behaviour as saturatingPrice in agents/fixed_spread_maker.cpp (a shared header would
// have to sit beside both includers under the core dependency guard): a whole-number double
// as a Price, saturated to one tick outside the valid range. The caller has checked that the
// double is finite (a NaN converted to an integer is undefined behaviour).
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

std::optional<Price> floorPrice(double x) {
    if (!std::isfinite(x)) {
        return std::nullopt;
    }
    return saturatingPrice(std::floor(x));
}

std::optional<Price> ceilPrice(double x) {
    if (!std::isfinite(x)) {
        return std::nullopt;
    }
    return saturatingPrice(std::ceil(x));
}

}  // namespace

Quote QuoteBuilder::build(const QuoteInputs& in, const QuoteParams& params) const noexcept {
    Quote quote;
    const QuoteConstants& c = constants_;
    if (c.quote_qty < 1) {
        quote.violation = true;
        return quote;
    }

    const bool both = in.rival_bid.has_value() && in.rival_ask.has_value();
    quote.fallback_used = !both;

    const double q_lots = static_cast<double>(in.inventory) / static_cast<double>(c.quote_qty);
    const double kappa = params.skew_multiplier * c.gamma * in.sigma * in.sigma * c.h;
    // Both integers are below 2^53, so the sum and the half are exact.
    const double m0 = both ? static_cast<double>(*in.rival_bid + *in.rival_ask) / 2.0
                           : in.m0_fallback;
    const double flow = in.beta * in.ofi;
    const double shift = flow - kappa * q_lots;
    const double r = (m0 + flow) - kappa * q_lots;
    const double f_a = params.floor_multiplier * in.a;
    const double w = std::isfinite(f_a) ? std::max(f_a, 0.5) : f_a;  // a non-finite w stays bad
    const double d = static_cast<double>(placementOffset(params.placement));

    quote.fractional_shift = std::isfinite(shift) && shift != std::floor(shift);

    // Room on each side, clamped so the subtraction cannot overflow: beyond
    // +-(limit + quote_qty) the side has full size or no room either way.
    const Qty bound = c.inventory_limit > 0 ? c.inventory_limit + c.quote_qty : c.quote_qty;
    const Qty q_clamped = std::clamp(in.inventory, -bound, bound);
    const Qty bid_room = c.inventory_limit - q_clamped;
    const Qty ask_room = c.inventory_limit + q_clamped;
    const Qty bid_qty = std::min(c.quote_qty, bid_room);
    const Qty ask_qty = std::min(c.quote_qty, ask_room);
    if (bid_room < c.quote_qty || ask_room < c.quote_qty) {
        quote.limit_bound = true;
    }

    // Bid.
    if (bid_qty > 0) {
        const double floor_arg = in.rival_bid ? r - w : r - w - c.default_markup;
        const std::optional<Price> floor_term = floorPrice(floor_arg);
        std::optional<Price> place_term;
        bool ok = floor_term.has_value();
        if (in.rival_bid) {
            place_term = floorPrice(static_cast<double>(*in.rival_bid) + d + shift);
            ok = ok && place_term.has_value();
        }
        if (ok) {
            Price price = *floor_term;
            if (place_term) {
                price = std::min(price, *place_term);
            }
            if (in.rival_ask) {
                price = std::min(price, *in.rival_ask - 1);
            }
            if (isValidPrice(price)) {
                quote.bid = QuoteLevel{price, bid_qty};
                quote.floor_bound_bid =
                    place_term && price == *floor_term && *floor_term < *place_term;
            } else {
                quote.violation = true;
            }
        } else {
            quote.violation = true;
        }
    }

    // Ask.
    if (ask_qty > 0) {
        const double floor_arg = in.rival_ask ? r + w : r + w + c.default_markup;
        const std::optional<Price> floor_term = ceilPrice(floor_arg);
        std::optional<Price> place_term;
        bool ok = floor_term.has_value();
        if (in.rival_ask) {
            place_term = ceilPrice(static_cast<double>(*in.rival_ask) - d + shift);
            ok = ok && place_term.has_value();
        }
        if (ok) {
            Price price = *floor_term;
            if (place_term) {
                price = std::max(price, *place_term);
            }
            if (in.rival_bid) {
                price = std::max(price, *in.rival_bid + 1);
            }
            if (isValidPrice(price)) {
                quote.ask = QuoteLevel{price, ask_qty};
                quote.floor_bound_ask =
                    place_term && price == *floor_term && *floor_term > *place_term;
            } else {
                quote.violation = true;
            }
        } else {
            quote.violation = true;
        }
    }
    return quote;
}

}  // namespace equilibrium
