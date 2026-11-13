#include "reference_book.hpp"

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <string>
#include <vector>

namespace equilibrium {

ReferenceBook::ReferenceBook(Price opening_price, ReferenceBugs bugs)
    : opening_price_(opening_price), bugs_(bugs) {}

// ---------------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------------

std::optional<std::size_t> ReferenceBook::indexOf(OrderId id) const {
    for (std::size_t i = 0; i < entries_.size(); ++i) {
        if (entries_[i].order.id == id) {
            return i;
        }
    }
    return std::nullopt;
}

bool ReferenceBook::hasPriority(const Entry& a, const Entry& b) const {
    if (a.order.price != b.order.price) {
        // Best price first: highest bid, lowest ask.
        return a.order.side == Side::Buy ? a.order.price > b.order.price
                                         : a.order.price < b.order.price;
    }
    // Same price: the older order first (the newer one first, with the lifo defect).
    return bugs_.lifo_within_level ? a.arrival > b.arrival : a.arrival < b.arrival;
}

std::vector<ReferenceBook::Entry> ReferenceBook::sortedSide(Side side) const {
    std::vector<Entry> side_entries;
    for (const Entry& entry : entries_) {
        if (entry.order.side == side) {
            side_entries.push_back(entry);
        }
    }
    std::sort(side_entries.begin(), side_entries.end(),
              [this](const Entry& a, const Entry& b) { return hasPriority(a, b); });
    return side_entries;
}

std::optional<std::size_t> ReferenceBook::bestCrossable(const NewOrder& incoming,
                                                        bool bounded) const {
    std::optional<std::size_t> best_index;
    for (std::size_t i = 0; i < entries_.size(); ++i) {
        const RestingOrder& candidate = entries_[i].order;
        if (candidate.side == incoming.side) {
            continue;  // only the opposite side can be met
        }
        if (bounded) {
            // A buy meets asks at or below its limit; a sell meets bids at or above it.
            // (strict_cross: at the limit does not count.)
            bool crosses = false;
            if (incoming.side == Side::Buy) {
                crosses = bugs_.strict_cross ? candidate.price < incoming.price
                                             : candidate.price <= incoming.price;
            } else {
                crosses = bugs_.strict_cross ? candidate.price > incoming.price
                                             : candidate.price >= incoming.price;
            }
            if (!crosses) {
                continue;
            }
        }
        if (!best_index || hasPriority(entries_[i], entries_[*best_index])) {
            best_index = i;
        }
    }
    return best_index;
}

// ---------------------------------------------------------------------------------
// submit and cancel
// ---------------------------------------------------------------------------------

SubmitResult ReferenceBook::submit(const NewOrder& order) {
    SubmitResult result;

    // Validation, in the header's order. A rejected order changes nothing.
    if (order.qty < kMinOrderQty || order.qty > kMaxOrderQty) {
        result.status = SubmitStatus::InvalidQuantity;
        return result;
    }
    if (order.type != OrderType::Market &&
        (order.price < kMinPriceTicks || order.price > kMaxPriceTicks)) {
        result.status = SubmitStatus::InvalidPrice;
        return result;
    }
    if (indexOf(order.id)) {
        result.status = SubmitStatus::DuplicateId;
        return result;
    }

    // The walk. A Market order has no price bound (market_honours_price breaks that).
    const bool bounded = order.type != OrderType::Market || bugs_.market_honours_price;
    Qty remaining = order.qty;

    for (;;) {
        const bool filled = remaining <= 0;
        if (filled && !bugs_.stp_past_exhaustion) {
            break;
        }
        const std::optional<std::size_t> met = bestCrossable(order, bounded);
        if (!met) {
            break;
        }
        Entry& resting = entries_[*met];

        // Self-trade prevention: the same agent, except the noise account.
        bool same_trader = resting.order.agent == order.agent;
        if (order.agent == kNoiseAgent && !bugs_.stp_on_noise) {
            same_trader = false;
        }
        if (bugs_.stp_off) {
            same_trader = false;
        }
        if (same_trader) {
            result.self_trade_cancelled.push_back(resting.order.id);
            if (bugs_.stp_consumes_qty) {
                remaining = std::max<Qty>(0, remaining - resting.order.remaining);
            }
            entries_.erase(entries_.begin() + static_cast<std::ptrdiff_t>(*met));
            continue;
        }
        if (filled) {
            break;  // only reachable with stp_past_exhaustion: another agent's order
        }

        // A trade for the smaller of the two remaining quantities, at the resting
        // price (trade_at_incoming_price breaks that for Limit and Ioc).
        const Qty traded = std::min(remaining, resting.order.remaining);
        Trade trade;
        trade.resting_id = resting.order.id;
        trade.resting_agent = resting.order.agent;
        trade.incoming_id = order.id;
        trade.incoming_agent = order.agent;
        trade.aggressor = order.side;
        trade.price = resting.order.price;
        if (bugs_.trade_at_incoming_price && order.type != OrderType::Market) {
            trade.price = order.price;
        }
        trade.qty = traded;
        resting.order.remaining -= traded;
        trade.resting_remaining = resting.order.remaining;
        remaining -= traded;
        result.trades.push_back(trade);

        if (resting.order.remaining == 0) {
            entries_.erase(entries_.begin() + static_cast<std::ptrdiff_t>(*met));
        } else if (bugs_.partial_fill_loses_priority) {
            resting.arrival = next_arrival_++;
        }
    }

    if (!result.trades.empty()) {
        last_trade_price_ = bugs_.last_trade_from_first_fill ? result.trades.front().price
                                                             : result.trades.back().price;
    }

    // What is left: a Limit order rests at the back of its level; Ioc and Market drop it.
    const bool rests = order.type == OrderType::Limit || (order.type == OrderType::Ioc &&
                                                          bugs_.ioc_rests);
    if (rests && remaining > 0) {
        Entry entry;
        entry.order = RestingOrder{order.id, order.agent, order.side, order.price, remaining};
        entry.arrival = next_arrival_++;
        entry.original_qty = remaining;
        entries_.push_back(entry);
        result.resting_qty = remaining;
    }
    return result;
}

std::optional<Qty> ReferenceBook::cancel(OrderId id) {
    const std::optional<std::size_t> index = indexOf(id);
    if (!index) {
        return std::nullopt;
    }
    const Qty remaining = entries_[*index].order.remaining;
    entries_.erase(entries_.begin() + static_cast<std::ptrdiff_t>(*index));
    return remaining;
}

// ---------------------------------------------------------------------------------
// Queries
// ---------------------------------------------------------------------------------

std::optional<Price> ReferenceBook::bestBid() const {
    std::optional<Price> best_price;
    for (const Entry& entry : entries_) {
        if (entry.order.side == Side::Buy && (!best_price || entry.order.price > *best_price)) {
            best_price = entry.order.price;
        }
    }
    return best_price;
}

std::optional<Price> ReferenceBook::bestAsk() const {
    std::optional<Price> best_price;
    for (const Entry& entry : entries_) {
        if (entry.order.side == Side::Sell && (!best_price || entry.order.price < *best_price)) {
            best_price = entry.order.price;
        }
    }
    return best_price;
}

BestPrices ReferenceBook::best() const {
    return BestPrices{bestBid(), bestAsk()};
}

BestPrices ReferenceBook::bestExcluding(AgentId agent) const {
    BestPrices result;
    for (const Entry& entry : entries_) {
        if (entry.order.agent == agent) {
            continue;
        }
        if (bugs_.best_excluding_drops_level) {
            // The defect: a level is ignored if the agent has any order in it.
            bool agent_in_level = false;
            for (const Entry& other : entries_) {
                if (other.order.agent == agent && other.order.side == entry.order.side &&
                    other.order.price == entry.order.price) {
                    agent_in_level = true;
                }
            }
            if (agent_in_level) {
                continue;
            }
        }
        std::optional<Price>& slot = entry.order.side == Side::Buy ? result.bid : result.ask;
        const bool better = entry.order.side == Side::Buy ? entry.order.price > slot.value_or(0)
                                                          : entry.order.price < slot.value_or(0);
        if (!slot || better) {
            slot = entry.order.price;
        }
    }
    return result;
}

std::optional<Price> ReferenceBook::lastTradePrice() const {
    return last_trade_price_;
}

double ReferenceBook::referencePrice() const {
    const std::optional<Price> bid = bestBid();
    const std::optional<Price> ask = bestAsk();
    if (bid && ask) {
        // Both prices are below 2^53, so the sum and the half are exact in a double.
        return (static_cast<double>(*bid) + static_cast<double>(*ask)) / 2.0;
    }
    if (last_trade_price_) {
        return static_cast<double>(*last_trade_price_);
    }
    return static_cast<double>(opening_price_);
}

std::vector<LevelSummary> ReferenceBook::depth(Side side, std::size_t max_levels) const {
    std::vector<LevelSummary> levels;
    for (const Entry& entry : sortedSide(side)) {  // best first, so equal prices are adjacent
        const Qty qty = bugs_.depth_uses_original_qty ? entry.original_qty
                                                      : entry.order.remaining;
        if (!levels.empty() && levels.back().price == entry.order.price) {
            levels.back().qty += qty;
            levels.back().orders += 1;
        } else {
            if (levels.size() == max_levels) {
                break;
            }
            levels.push_back(LevelSummary{entry.order.price, qty, 1});
        }
    }
    return levels;
}

std::vector<RestingOrder> ReferenceBook::orders(Side side) const {
    std::vector<RestingOrder> result;
    for (const Entry& entry : sortedSide(side)) {
        result.push_back(entry.order);
    }
    return result;
}

std::optional<RestingOrder> ReferenceBook::find(OrderId id) const {
    const std::optional<std::size_t> index = indexOf(id);
    if (!index) {
        return std::nullopt;
    }
    return entries_[*index].order;
}

std::size_t ReferenceBook::orderCount() const {
    return entries_.size();
}

std::string ReferenceBook::invariantViolation() const {
    for (std::size_t i = 0; i < entries_.size(); ++i) {
        const RestingOrder& order = entries_[i].order;
        if (order.remaining < kMinOrderQty || order.remaining > kMaxOrderQty) {
            return "order " + std::to_string(order.id.value) + " has remaining " +
                   std::to_string(order.remaining);
        }
        if (order.price < kMinPriceTicks || order.price > kMaxPriceTicks) {
            return "order " + std::to_string(order.id.value) + " has price " +
                   std::to_string(order.price);
        }
        for (std::size_t j = i + 1; j < entries_.size(); ++j) {
            if (entries_[j].order.id == order.id) {
                return "id " + std::to_string(order.id.value) + " rests twice";
            }
        }
    }
    return "";
}

}  // namespace equilibrium
