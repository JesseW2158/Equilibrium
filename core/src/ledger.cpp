#include "equilibrium/ledger.hpp"

#include "ledger_detail.hpp"

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <string>
#include <vector>

#include "equilibrium/order_book.hpp"
#include "equilibrium/types.hpp"

namespace equilibrium {
namespace {

constexpr std::int64_t kInt64Max = std::numeric_limits<std::int64_t>::max();
constexpr std::int64_t kInt64Min = std::numeric_limits<std::int64_t>::min();

// Checked arithmetic in portable standard C++ (no __builtin_*_overflow: MSVC lacks
// them). Each function compares against the limit using only operations that cannot
// themselves overflow, returns false on overflow, and writes `out` only on success.

[[nodiscard]] bool checkedAdd(std::int64_t a, std::int64_t b, std::int64_t& out) noexcept {
    if (b > 0 && a > kInt64Max - b) {
        return false;
    }
    if (b < 0 && a < kInt64Min - b) {
        return false;
    }
    out = a + b;
    return true;
}

[[nodiscard]] bool checkedSub(std::int64_t a, std::int64_t b, std::int64_t& out) noexcept {
    if (b > 0 && a < kInt64Min + b) {
        return false;
    }
    if (b < 0 && a > kInt64Max + b) {
        return false;
    }
    out = a - b;
    return true;
}

[[nodiscard]] bool checkedMul(std::int64_t a, std::int64_t b, std::int64_t& out) noexcept {
    if (a == 0 || b == 0) {
        out = 0;
        return true;
    }
    // The quotients below never divide INT64_MIN by -1: that division only appears for
    // a > 0 (divisor a) or b > 0 (divisor b), and INT64_MAX / -1 is representable.
    if (a > 0) {
        if (b > 0 ? a > kInt64Max / b : b < kInt64Min / a) {
            return false;
        }
    } else {
        if (b > 0 ? a < kInt64Min / b : a < kInt64Max / b) {
            return false;
        }
    }
    out = a * b;
    return true;
}

}  // namespace

namespace detail {

// Moves `qty` shares and qty * price cash from the seller to the buyer, all or nothing:
// all four new balances and the notional are computed with checked arithmetic first,
// and the four references are written only when every check has passed. The buyer and
// seller must be different accounts (the references must not alias); Ledger::apply
// handles a self-trade before calling this.
[[nodiscard]] bool settleTrade(Qty& buyer_inventory, Cash& buyer_cash, Qty& seller_inventory,
                               Cash& seller_cash, Qty qty, Price price) noexcept {
    Cash notional = 0;
    if (!checkedMul(qty, price, notional)) {
        return false;
    }
    Qty new_buyer_inventory = 0;
    Qty new_seller_inventory = 0;
    Cash new_buyer_cash = 0;
    Cash new_seller_cash = 0;
    if (!checkedAdd(buyer_inventory, qty, new_buyer_inventory) ||
        !checkedSub(seller_inventory, qty, new_seller_inventory) ||
        !checkedSub(buyer_cash, notional, new_buyer_cash) ||
        !checkedAdd(seller_cash, notional, new_seller_cash)) {
        return false;
    }
    buyer_inventory = new_buyer_inventory;
    seller_inventory = new_seller_inventory;
    buyer_cash = new_buyer_cash;
    seller_cash = new_seller_cash;
    return true;
}

// "" if the exact sum of `values` is zero, else a description of `what` and the sum.
//
// Why not a plain int64_t accumulation: a partial sum can leave the int64_t range even
// when the total is zero (+9e18, +9e18, -9e18, -9e18), and that is undefined behaviour.
// Why not a std::uint64_t accumulation (wrap-around is defined) tested against zero: a
// modular sum of zero only proves the true sum is a multiple of 2^64, and with four or
// more accounts the true sum can be exactly 2^64 (four balances of 2^62), which would be
// accepted as conserved. So the sum is made exact: every value is split into its high
// part (x >> 32, arithmetic in C++20, in [-2^31, 2^31)) and its low part (the low 32
// bits, in [0, 2^32)), x = high * 2^32 + low, and the two parts are accumulated
// separately. Neither accumulator can overflow for fewer than 2^31 accounts. At the
// end the carry out of the low part is folded into the high part, so the exact sum is
// high * 2^32 + low with 0 <= low < 2^32, and it is zero exactly when both are zero.
[[nodiscard]] std::string describeSum(const char* what,
                                      const std::vector<std::int64_t>& values) {
    constexpr std::uint64_t kLowMask = 0xFFFF'FFFFULL;
    std::int64_t high = 0;
    std::uint64_t low = 0;
    for (const std::int64_t x : values) {
        high += x >> 32;
        low += static_cast<std::uint64_t>(x) & kLowMask;
    }
    high += static_cast<std::int64_t>(low >> 32);
    low &= kLowMask;
    if (high == 0 && low == 0) {
        return "";
    }
    std::string text = std::string(what) + " sum is ";
    constexpr std::int64_t kHighLimit = std::int64_t{1} << 31;
    if (high >= -kHighLimit && high < kHighLimit) {
        // high * 2^32 lies in [-2^63, 2^63 - 2^32] and low < 2^32, so this fits.
        const std::int64_t sum = high * (std::int64_t{1} << 32) + static_cast<std::int64_t>(low);
        text += std::to_string(sum);
    } else {
        text += "outside the int64 range (" + std::to_string(high) + " * 2^32 + " +
                std::to_string(low) + ")";
    }
    text += ", expected 0";
    return text;
}

}  // namespace detail

Ledger::Ledger(std::size_t accounts) : inventory_(accounts, 0), cash_(accounts, 0) {}

bool Ledger::apply(const Trade& trade) noexcept {
    assert(trade.qty >= kMinOrderQty && trade.qty <= kMaxOrderQty);
    assert(trade.price >= kMinPriceTicks && trade.price <= kMaxPriceTicks);
    const AgentId buyer = trade.aggressor == Side::Buy ? trade.incoming_agent : trade.resting_agent;
    const AgentId seller =
        trade.aggressor == Side::Buy ? trade.resting_agent : trade.incoming_agent;
    assert(buyer.value < inventory_.size() && seller.value < inventory_.size());

    if (buyer == seller) {
        // Noise against noise: shares and cash both go out and come back, so the
        // account is exactly as it was. Doing nothing (rather than adding and then
        // subtracting) cannot report a false overflow for an account near a limit.
        return true;
    }
    return detail::settleTrade(inventory_[buyer.value], cash_[buyer.value],
                               inventory_[seller.value], cash_[seller.value], trade.qty,
                               trade.price);
}

Qty Ledger::inventory(AgentId agent) const {
    assert(agent.value < inventory_.size());
    return inventory_[agent.value];
}

Cash Ledger::cash(AgentId agent) const {
    assert(agent.value < cash_.size());
    return cash_[agent.value];
}

std::size_t Ledger::accounts() const noexcept {
    return inventory_.size();
}

std::string Ledger::invariantViolation() const {
    std::string inventory_problem = detail::describeSum("inventory", inventory_);
    std::string cash_problem = detail::describeSum("cash", cash_);
    if (inventory_problem.empty()) {
        return cash_problem;
    }
    if (cash_problem.empty()) {
        return inventory_problem;
    }
    return inventory_problem + "; " + cash_problem;
}

}  // namespace equilibrium
