#pragma once
// QuoteBuilder (ADR-010 s2): a pure function from plain inputs, QuoteParams and constants to
// a Quote. It reads no BookView and no estimator, so the runner's shadow-quote tool can call
// it on common inputs. With q_lots = q / quote_qty and kappa = s * gamma * sigma^2 * h:
//
//   m0    = mid(rival_bid, rival_ask) when both exist, else m0_fallback
//   r     = m0 + beta * ofi - kappa * q_lots          w = max(f * a, 0.5)
//   shift = beta * ofi - kappa * q_lots
//   bid   = min(floor(rival_bid + d + shift), floor(r - w), rival_ask - 1)
//   ask   = max(ceil(rival_ask - d + shift),  ceil(r + w),  rival_bid + 1)
//
// The post-only term is dropped when the opposite rival side is empty. A side with no rival
// quotes floor(r - w - default_markup) or ceil(r + w + default_markup), still bounded by the
// other rival side when it exists. Bids floor and asks ceil (ADR-001).
//
// Validity. A double becomes a Price only through a finite-checked, saturating floor or
// ceil. A non-finite term that a side uses is a violation; a finite term saturates one tick
// outside the valid range, and a side whose final price is not in [kMinPriceTicks,
// kMaxPriceTicks] is a violation. A violating side is not quoted and `violation` is set.
// A side with room (limit -/+ q) of at most 0 is not quoted and is not a violation.
//
// Flags describe the quote as a whole. floor_bound_bid/ask: that side is quoted, has a
// rival, and its floor term is strictly tighter than its placement term and is the price
// (a no-rival side is governed by the fallback instead, so is never floor-bound).
// fallback_used: at least one rival side is empty. limit_bound: on some side the room is
// below quote_qty (reduced size or suppressed). fractional_shift: shift is finite and not
// an integer.

#include <optional>

#include "equilibrium/dealer/quote_params.hpp"
#include "equilibrium/types.hpp"

namespace equilibrium {

struct QuoteConstants {
    Qty quote_qty = 10;
    double gamma = 0.0;
    double h = 1.0;
    double default_markup = 1.0;
    Qty inventory_limit = 1000;  // shares
};

struct QuoteInputs {
    std::optional<Price> rival_bid;  // bestExcludingSelf
    std::optional<Price> rival_ask;
    double m0_fallback = 0.0;  // used when either rival side is empty (the caller's chain)
    double ofi = 0.0;
    double beta = 0.0;
    double sigma = 0.0;
    double a = 0.0;
    Qty inventory = 0;  // shares
};

struct QuoteLevel {
    Price price = 0;
    Qty qty = 0;
};

struct Quote {
    std::optional<QuoteLevel> bid;
    std::optional<QuoteLevel> ask;
    bool floor_bound_bid = false;
    bool floor_bound_ask = false;
    bool fallback_used = false;
    bool limit_bound = false;
    bool fractional_shift = false;
    bool violation = false;
};

class QuoteBuilder {
public:
    explicit QuoteBuilder(const QuoteConstants& constants) noexcept : constants_(constants) {}

    [[nodiscard]] Quote build(const QuoteInputs& inputs, const QuoteParams& params) const noexcept;

    [[nodiscard]] const QuoteConstants& constants() const noexcept { return constants_; }

private:
    QuoteConstants constants_;
};

}  // namespace equilibrium
