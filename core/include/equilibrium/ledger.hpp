#pragma once
// Inventory and cash per account, changed only by trades. See ADR-001 (overflow
// budget) and ADR-003 (engine-owned ledger).
//
// Owned by the engine. Agents never see it: they learn about their own fills
// through Agent::onFill and nothing else.

#include <cstddef>
#include <string>
#include <vector>

#include "equilibrium/order_book.hpp"
#include "equilibrium/types.hpp"

namespace equilibrium {

class Ledger {
public:
    // Accounts AgentId{0} .. AgentId{accounts - 1}, all starting at zero.
    // AgentId 0 is the noise account.
    explicit Ledger(std::size_t accounts);

    // Books one trade: `trade.qty` shares move from seller to buyer, and
    // qty * price cash moves from buyer to seller. The buyer is
    // trade.incoming_agent if trade.aggressor is Buy, else trade.resting_agent.
    //
    // Checked arithmetic (ADR-001): if any product or resulting balance would
    // overflow int64_t, nothing changes and false is returned; the engine then
    // halts the run. Returns true otherwise.
    //
    // A trade whose buyer and seller are the same account (noise against noise)
    // leaves that account exactly as it was.
    // Precondition: both agents < accounts(); price and qty within their valid
    // ranges (types.hpp), so the product alone cannot overflow.
    [[nodiscard]] bool apply(const Trade& trade) noexcept;

    [[nodiscard]] Qty inventory(AgentId agent) const;  // precondition: agent < accounts()
    [[nodiscard]] Cash cash(AgentId agent) const;      // precondition: agent < accounts()
    [[nodiscard]] std::size_t accounts() const noexcept;

    // "" if inventories sum to 0 and cash sums to 0 over all accounts (ADR-003),
    // else a description. The sums are computed without undefined behaviour even
    // if a partial sum would leave the int64_t range.
    [[nodiscard]] std::string invariantViolation() const;

private:
    std::vector<Qty> inventory_;
    std::vector<Cash> cash_;
};

}  // namespace equilibrium
