#include "quote_log.hpp"

#include <algorithm>
#include <ostream>
#include <string>
#include <tuple>
#include <utility>
#include <variant>

namespace equilibrium::runner {

QuoteRecorder::QuoteRecorder(std::unique_ptr<Agent> inner, std::uint32_t agent,
                             std::vector<QuoteRow>& rows)
    : inner_(std::move(inner)), agent_(agent), rows_(&rows) {}

AgentAction QuoteRecorder::act(const BookView& view) {
    QuoteRow row;
    row.step = view.step();
    row.agent = agent_;
    row.inventory_before_act = inventory_;
    AgentAction action = inner_->act(view);
    for (const OrderRequest& order : action.orders) {
        if (order.type == OrderType::Limit) {
            (order.side == Side::Buy ? row.bid : row.ask) = order.price;
        }
    }
    rows_->push_back(row);
    return action;
}

void QuoteRecorder::onFill(const Fill& fill) {
    inventory_ += fill.side == Side::Buy ? fill.qty : -fill.qty;
    inner_->onFill(fill);
}

void QuoteRecorder::drainParentRecords(std::vector<ParentRecord>& out) {
    inner_->drainParentRecords(out);
}

SeatFactory withQuoteLog(SeatFactory inner, const Config& config, std::vector<QuoteRow>& rows) {
    return [inner = std::move(inner), seat_configs = config.seats,
            &rows](const MarketGenerator& market) {
        std::vector<Seat> seats = inner(market);
        for (std::size_t i = 0; i < seats.size() && i < seat_configs.size(); ++i) {
            if (std::holds_alternative<CompetitiveDealerConfig>(seat_configs[i])) {
                seats[i].agent = std::make_unique<QuoteRecorder>(
                    std::move(seats[i].agent), static_cast<std::uint32_t>(i + 1), rows);
            }
        }
        return seats;
    };
}

void writeQuotesCsv(std::ostream& out, std::vector<QuoteRow> rows) {
    std::stable_sort(rows.begin(), rows.end(), [](const QuoteRow& a, const QuoteRow& b) {
        return std::tie(a.step, a.agent) < std::tie(b.step, b.agent);
    });
    out << "step,agent,bid,ask,inventory_before_act\n";
    for (const QuoteRow& row : rows) {
        out << std::to_string(row.step) << ',' << std::to_string(row.agent) << ',';
        if (row.bid) {
            out << std::to_string(*row.bid);
        }
        out << ',';
        if (row.ask) {
            out << std::to_string(*row.ask);
        }
        out << ',' << std::to_string(row.inventory_before_act) << '\n';
    }
}

}  // namespace equilibrium::runner
