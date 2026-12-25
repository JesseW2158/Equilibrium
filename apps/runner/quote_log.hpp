#pragma once
// The quote log of ADR-011 s8: a recording decorator for every competitive-dealer seat,
// written as quotes.csv by --mode evaluate. The run itself is unchanged.

#include <cstddef>
#include <cstdint>
#include <iosfwd>
#include <memory>
#include <optional>
#include <vector>

#include "equilibrium/agent.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/engine.hpp"
#include "equilibrium/types.hpp"

namespace equilibrium::runner {

// One act of one dealer: the limit orders it posted (the dealer cancels everything and
// re-quotes at each act) and its inventory before the act.
struct QuoteRow {
    std::int64_t step = 0;
    std::uint32_t agent = 0;
    std::optional<Price> bid;
    std::optional<Price> ask;
    Qty inventory_before_act = 0;

    bool operator==(const QuoteRow&) const = default;
};

// Forwards act(), onFill() and drainParentRecords() unchanged to `inner`, and appends one row
// per act. The recorder cannot see a rejection: a rejected order raises rejected_orders,
// which invalidates the seed for checks 4-6.
class QuoteRecorder final : public Agent {
public:
    QuoteRecorder(std::unique_ptr<Agent> inner, std::uint32_t agent, std::vector<QuoteRow>& rows);

    [[nodiscard]] AgentAction act(const BookView& view) override;
    void onFill(const Fill& fill) override;
    void drainParentRecords(std::vector<ParentRecord>& out) override;

private:
    std::unique_ptr<Agent> inner_;
    std::uint32_t agent_;
    std::vector<QuoteRow>* rows_;
    Qty inventory_ = 0;
};

// The seats of `inner`, each competitive_dealer seat of `config` wrapped in a QuoteRecorder
// after `inner` returned (so a DealerSeatCollector inside `inner` sees only unwrapped seats).
// `rows` must outlive the engine.
[[nodiscard]] SeatFactory withQuoteLog(SeatFactory inner, const Config& config,
                                       std::vector<QuoteRow>& rows);

// step,agent,bid,ask,inventory_before_act, ordered by step then agent. An absent side is an
// empty field.
void writeQuotesCsv(std::ostream& out, std::vector<QuoteRow> rows);

}  // namespace equilibrium::runner
