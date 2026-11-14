#pragma once
// Units and identifiers shared by the whole core. See ADR-001.
//
// Prices are integer ticks (the tick size is 1 by definition), quantities are
// integer shares, and cash is integer tick-shares. Nothing in the order book is
// floating point. A double becomes a Price only at quote construction, by
// flooring a buy price and ceiling a sell price (rounding away from the touch).

#include <compare>
#include <cstddef>
#include <cstdint>
#include <functional>

namespace equilibrium {

using Price = std::int64_t;  // ticks
using Qty = std::int64_t;    // shares
using Cash = std::int64_t;   // tick-shares (price x quantity)

// Valid order prices and quantities (ADR-001). With these bounds one trade's
// notional is at most 10^14, a factor of about 10^5 below INT64_MAX, so
// price x quantity never overflows.
inline constexpr Price kMinPriceTicks = 1;
inline constexpr Price kMaxPriceTicks = 1'000'000'000;
inline constexpr Qty kMinOrderQty = 1;
inline constexpr Qty kMaxOrderQty = 100'000;

// Distinct strong types, so an OrderId cannot be passed where an AgentId is
// expected or the other way round. Aggregates: OrderId{7}, id.value.
struct OrderId {
    std::uint64_t value = 0;

    auto operator<=>(const OrderId&) const = default;
};

struct AgentId {
    std::uint32_t value = 0;

    auto operator<=>(const AgentId&) const = default;
};

// Ledger account 0: the noise flow, one account standing in for many independent
// traders. Exempt from self-trade prevention (spec C12).
inline constexpr AgentId kNoiseAgent{0};

enum class Side : std::uint8_t { Buy, Sell };

[[nodiscard]] constexpr Side opposite(Side side) noexcept {
    return side == Side::Buy ? Side::Sell : Side::Buy;
}

}  // namespace equilibrium

template <>
struct std::hash<equilibrium::OrderId> {
    std::size_t operator()(equilibrium::OrderId id) const noexcept {
        return std::hash<std::uint64_t>{}(id.value);
    }
};

template <>
struct std::hash<equilibrium::AgentId> {
    std::size_t operator()(equilibrium::AgentId id) const noexcept {
        return std::hash<std::uint32_t>{}(id.value);
    }
};
