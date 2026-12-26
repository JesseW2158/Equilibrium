#include "equilibrium_web/live_session.hpp"

#include <algorithm>
#include <deque>

#include "equilibrium/learn/run.hpp"
#include "equilibrium/run_summary.hpp"

namespace equilibrium::web {

// Keeps what a snapshot needs and the engine does not: the engine's own market and book are
// not meaningful after a halt, so every scalar is the last completed step's.
class LiveSession::Recorder final : public StepSink {
public:
    explicit Recorder(const Config& config)
        : fundamental(static_cast<double>(config.market.opening_price_ticks)),
          reference_price(fundamental) {
        for (std::size_t i = 0; i <= config.seats.size(); ++i) {
            agents.push_back({AgentId{static_cast<std::uint32_t>(i)}});
        }
    }

    void onStep(const StepSnapshot& snapshot) override {
        step = snapshot.step;
        fundamental = snapshot.fundamental;
        regime = snapshot.regime;
        reference_price = snapshot.reference_price;
        agents.assign(snapshot.agents.begin(), snapshot.agents.end());
        for (const TradeRecord& trade : snapshot.trade_records) {
            tape.push_back({snapshot.step, trade});
            if (tape.size() > kSnapshotTape) {
                tape.pop_front();
            }
        }
        // Only for its gap rule, so that it is the evaluation's.
        summary.onStep(snapshot);
    }

    std::int64_t step = 0;
    double fundamental;
    double reference_price;
    Regime regime = Regime::Quiet;
    std::vector<AgentState> agents;
    std::deque<SnapshotTrade> tape;
    SummaryAccumulator summary;
};

namespace {

std::vector<SnapshotLevel> levels(const OrderBook& book, Side side, AgentId followed) {
    std::vector<SnapshotLevel> out;
    for (const RestingOrder& order : book.orders(side)) {  // priority order: best price first
        if (out.empty() || out.back().price != order.price) {
            if (out.size() == kSnapshotLevels) {
                break;
            }
            out.push_back({order.price, 0, 0});
        }
        out.back().qty += order.remaining;
        if (order.agent == followed) {
            out.back().followed_qty += order.remaining;
        }
    }
    return out;
}

}  // namespace

LiveSession::LiveSession(const Config& config)
    : recorder_(std::make_unique<Recorder>(config)),
      engine_(std::make_unique<SimulationEngine>(config, recorder_.get())),
      total_steps_(config.run.steps) {}

LiveSession::~LiveSession() = default;

void LiveSession::advance(std::int64_t steps) {
    const std::int64_t count = std::min(steps, total_steps_ - engine_->stepsCompleted());
    if (count > 0) {
        static_cast<void>(engine_->run(count));  // snapshot() reads the status
    }
}

Snapshot LiveSession::snapshot(AgentId followed) const {
    Snapshot s;
    s.step = recorder_->step;
    s.total_steps = total_steps_;
    s.status = engine_->status();
    const double gap = recorder_->summary.maxReferenceGap();  // +infinity if not finite
    s.diverged = gap > kMaxReferenceGapTicks;
    s.fundamental = recorder_->fundamental;
    s.reference_price = recorder_->reference_price;
    s.regime = recorder_->regime;
    s.followed = followed;
    if (s.status == EngineStatus::Running) {
        s.bids = levels(engine_->book(), Side::Buy, followed);
        s.asks = levels(engine_->book(), Side::Sell, followed);
    }
    s.tape.assign(recorder_->tape.begin(), recorder_->tape.end());
    s.agents = recorder_->agents;
    return s;
}

std::size_t LiveSession::accounts() const noexcept {
    return recorder_->agents.size();
}

}  // namespace equilibrium::web
