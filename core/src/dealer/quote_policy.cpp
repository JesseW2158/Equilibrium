#include "equilibrium/dealer/quote_policy.hpp"

#include <cstddef>
#include <cstdint>
#include <optional>
#include <span>

#include "equilibrium/agent.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/dealer/quote_builder.hpp"
#include "equilibrium/order_book.hpp"
#include "equilibrium/types.hpp"

namespace equilibrium {

QuotePolicy::QuotePolicy(const CompetitiveDealerConfig& config, double opening_price)
    : beta_(config.beta_ticks),
      opening_price_(opening_price),
      ofi_(config.ofi_window_steps),
      volatility_(config.sigma_prior_ticks, config.sigma_half_life_steps),
      adverse_(config.horizon_steps, config.a_prior_ticks, config.a_volume_memory_shares) {}

QuoteInputs QuotePolicy::inputs(const BookView& view, Qty inventory) {
    const std::int64_t t = view.step();

    if (t > last_step_) {
        // 1. Trades not yet read, in order, up to the first one of step t or later.
        double buy_volume = 0.0;   // aggressor volume of step t - 1
        double sell_volume = 0.0;
        for (const PublicTrade& trade : view.tape()) {
            if (trade.seq <= last_seq_) {
                continue;
            }
            if (trade.step >= t) {
                break;
            }
            ofi_.add(trade);
            last_seq_ = trade.seq;
            if (trade.step == t - 1) {
                (trade.aggressor == Side::Buy ? buy_volume : sell_volume) +=
                    static_cast<double>(trade.qty);
            }
        }

        const std::span<const double> refs = view.preArrivalReferences();
        const auto have = static_cast<std::int64_t>(refs.size());
        if (t >= 2) {
            if (have >= t - 1) {
                // 2. Step t - 1 (entry t - 2 of the series).
                static_cast<void>(adverse_.feedStep(t - 1, buy_volume, sell_volume,
                                                    refs[static_cast<std::size_t>(t - 2)]));
                // 3. ref[t - 1] - ref[t - 2], once two references exist.
                if (t >= 3) {
                    volatility_.update(refs[static_cast<std::size_t>(t - 2)] -
                                       refs[static_cast<std::size_t>(t - 3)]);
                }
            } else {
                feeding_ok_ = false;
            }
        }
        last_step_ = t;
        previous_m0_ = last_m0_;  // the m0 of the step before this one
    }

    // 4. and 5. The rivals and m0.
    const BestPrices rivals = view.bestExcludingSelf();
    double fallback = opening_price_;
    if (const std::optional<Price> last_trade = view.lastTradePrice()) {
        fallback = static_cast<double>(*last_trade);
    } else if (previous_m0_) {
        fallback = *previous_m0_;
    }
    if (rivals.bid && rivals.ask) {
        // Both are integers below 2^53, so the sum and the half are exact.
        last_m0_ = static_cast<double>(*rivals.bid + *rivals.ask) / 2.0;
    } else {
        last_m0_ = fallback;
    }

    // 6. The inputs.
    QuoteInputs in;
    in.rival_bid = rivals.bid;
    in.rival_ask = rivals.ask;
    in.m0_fallback = fallback;
    in.ofi = ofi_.value(t);
    in.beta = beta_;
    in.sigma = volatility_.sigma();
    in.a = adverse_.a();
    in.inventory = inventory;
    return in;
}

bool QuotePolicy::consistent() const noexcept {
    return feeding_ok_ && ofi_.consistent() && volatility_.consistent() && adverse_.consistent();
}

}  // namespace equilibrium
