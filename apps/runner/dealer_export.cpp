#include "dealer_export.hpp"

#include <utility>
#include <variant>

namespace equilibrium::runner {

DealerSeatCollector::DealerSeatCollector(const Config& config) : config_(config) {
    for (std::size_t i = 0; i < config_.seats.size(); ++i) {
        if (std::holds_alternative<CompetitiveDealerConfig>(config_.seats[i])) {
            dealer_seats_.push_back(i);
        }
    }
}

SeatFactory DealerSeatCollector::factory() {
    return [this](const MarketGenerator& market) {
        std::vector<Seat> seats = makeSeats(config_, market);
        dealers_.assign(dealer_seats_.size(), nullptr);
        for (std::size_t k = 0; k < dealer_seats_.size(); ++k) {
            // makeSeats builds a CompetitiveDealer for exactly these seats (its visit is
            // exhaustive), so the static type is known from the config.
            dealers_[k] = static_cast<const CompetitiveDealer*>(seats[dealer_seats_[k]].agent.get());
        }
        return seats;
    };
}

std::vector<DealerSeatReport> DealerSeatCollector::collect() const {
    std::vector<DealerSeatReport> reports;
    reports.reserve(dealers_.size());
    for (std::size_t k = 0; k < dealers_.size(); ++k) {
        const CompetitiveDealer& dealer = *dealers_[k];
        DealerSeatReport report;
        report.seat_index = dealer_seats_[k];
        report.agent_id = static_cast<std::uint32_t>(dealer_seats_[k] + 1);
        report.diagnostics = dealer.diagnostics();
        report.burnin_shares = dealer.policy().adverseSelection().burnInShares();
        const DealerDiagnostics& d = report.diagnostics;
        report.estimators_consistent = d.ofi_consistent && d.volatility_consistent &&
                                       d.adverse_selection_consistent && d.policy_consistent;
        reports.push_back(std::move(report));
    }
    return reports;
}

}  // namespace equilibrium::runner
