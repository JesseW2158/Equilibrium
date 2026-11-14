#pragma once
// Private to equilibrium_core: not installed, not under core/include. The arithmetic
// that Ledger::apply and Ledger::invariantViolation are built on, declared here so
// that ledger.cpp and tests/core/test_ledger.cpp share one declaration. The tests use
// it to reach states the public API cannot: an inventory near INT64_MAX needs about
// 10^14 legal trades, and a non-conserving ledger cannot be built at all.

#include <cstdint>
#include <string>
#include <vector>

#include "equilibrium/types.hpp"

namespace equilibrium::detail {

// Moves qty shares and qty * price cash from seller to buyer, all or nothing: returns
// false and writes nothing if any product or new balance would overflow int64_t.
// Precondition: the buyer and seller references do not alias.
[[nodiscard]] bool settleTrade(Qty& buyer_inventory, Cash& buyer_cash, Qty& seller_inventory,
                               Cash& seller_cash, Qty qty, Price price) noexcept;

// "" if the exact sum of `values` is zero, else a description of `what` and the sum.
// Exact for any values (no undefined behaviour, no wrap-around).
[[nodiscard]] std::string describeSum(const char* what, const std::vector<std::int64_t>& values);

}  // namespace equilibrium::detail
