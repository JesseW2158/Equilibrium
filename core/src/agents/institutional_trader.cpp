#include "equilibrium/agents/institutional_trader.hpp"

#include <cassert>
#include <cmath>
#include <cstdint>
#include <utility>
#include <vector>

#include "equilibrium/agent.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/order_book.hpp"
#include "equilibrium/rng.hpp"
#include "equilibrium/types.hpp"

namespace equilibrium {

namespace {

// As in InformedTrader: the range is checked on the double, before the cast.
bool toPrice(double whole_ticks, Price& out) {
    if (!(whole_ticks >= static_cast<double>(kMinPriceTicks) &&
          whole_ticks <= static_cast<double>(kMaxPriceTicks))) {
        return false;
    }
    out = static_cast<Price>(whole_ticks);
    return true;
}

}  // namespace

InstitutionalTrader::InstitutionalTrader(const InstitutionalTraderConfig& config, Rng rng)
    : config_(config), rng_(std::move(rng)), next_start_step_(config.gap_steps + 1) {}

AgentAction InstitutionalTrader::act(const BookView& view) {
    AgentAction action;
    const std::int64_t t = view.step();
    last_act_step_ = t;

    if (!is_open_ && t == next_start_step_) {
        // One coin per parent, at its first step, whatever the book (ADR-003, ADR-004).
        open_ = ParentRecord{};
        open_.start_step = t;
        open_.end_step = t + config_.duration_steps - 1;
        open_.side = rng_.bernoulli(0.5) ? Side::Buy : Side::Sell;
        open_.parent_qty = config_.parent_qty;
        open_.arrival_reference = view.referencePrice();
        is_open_ = true;
        next_start_step_ = t + config_.duration_steps + config_.gap_steps;
    }
    if (!is_open_) {
        return action;
    }

    const std::int64_t interval = config_.duration_steps / config_.slices;
    const std::int64_t elapsed = t - open_.start_step;
    if (elapsed < 0 || elapsed % interval != 0) {
        return action;
    }
    const std::int64_t slice = elapsed / interval;
    if (slice >= config_.slices) {
        return action;
    }

    // Cumulative target after this slice; the unfilled remainder of earlier slices is
    // already part of target - filled.
    const Qty target = config_.parent_qty * (slice + 1) / config_.slices;
    const Qty child = target - open_.filled_qty;
    if (child < kMinOrderQty) {
        return action;
    }
    const double r = view.referencePrice();
    const double offset = config_.limit_offset_ticks;
    Price price = 0;
    const bool ok = open_.side == Side::Buy ? toPrice(std::floor(r + offset), price)
                                            : toPrice(std::ceil(r - offset), price);
    if (!ok) {
        return action;  // no child this step; the remainder rolls on
    }
    action.orders.push_back(OrderRequest{open_.side, OrderType::Ioc, price, child});
    return action;
}

void InstitutionalTrader::onFill(const Fill& fill) {
    assert(is_open_);
    if (!is_open_) {
        return;
    }
    open_.filled_qty += fill.qty;
    open_.filled_notional += fill.price * fill.qty;
}

void InstitutionalTrader::drainParentRecords(std::vector<ParentRecord>& out) {
    // The IOC fills of the last slice arrive after act() returns; the engine drains at
    // the end of the step, so the parent is complete here.
    if (is_open_ && last_act_step_ >= open_.end_step) {
        closed_.push_back(open_);
        is_open_ = false;
    }
    out.insert(out.end(), closed_.begin(), closed_.end());
    closed_.clear();
}

}  // namespace equilibrium
