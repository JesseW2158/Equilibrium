#include "output.hpp"

#include <nlohmann/json.hpp>

#include <array>
#include <charconv>
#include <cstddef>
#include <optional>
#include <ostream>
#include <string>
#include <type_traits>
#include <utility>
#include <variant>

#include "equilibrium_io/config_json.hpp"

namespace equilibrium::runner {

namespace {

constexpr std::string_view kMarketHeader =
    "step,fundamental,regime,best_bid,best_ask,mid,spread,reference_price,bid_depth,ask_depth,"
    "trades,volume,pre_arrival_ref\n";
constexpr std::string_view kAgentsHeader =
    "step,agent,inventory,cash,pnl_mid,pnl_fund,volume,fills\n";
constexpr std::string_view kTradesHeader =
    "step,seq,price,qty,aggressor,resting_agent,incoming_agent\n";
constexpr std::string_view kParentsHeader =
    "agent,start_step,end_step,side,parent_qty,filled_qty,filled_notional,arrival_reference,"
    "unfilled_qty\n";
constexpr std::string_view kSummaryHeader =
    "seed,agent,final_inventory,final_cash,final_pnl_mid,final_pnl_fund,max_drawdown_fund,"
    "mean_sq_inventory,volume,fills,steps,status,edge_fund,inventory_fund\n";

template <typename Int>
void appendInt(std::string& out, Int value) {
    static_assert(std::is_integral_v<Int>);
    std::array<char, 24> buffer{};
    const auto result = std::to_chars(buffer.data(), buffer.data() + buffer.size(), value);
    out.append(buffer.data(), result.ptr);
}

void appendDouble(std::string& out, double value) {
    std::array<char, 40> buffer{};
    const auto result = std::to_chars(buffer.data(), buffer.data() + buffer.size(), value);
    out.append(buffer.data(), result.ptr);
}

void appendOptionalInt(std::string& out, const std::optional<Price>& value) {
    if (value.has_value()) {
        appendInt(out, *value);
    }
}

const char* regimeName(Regime regime) noexcept {
    return regime == Regime::Quiet ? "quiet" : "stressed";
}

const char* sideName(Side side) noexcept {
    return side == Side::Buy ? "buy" : "sell";
}

const char* seatTypeName(const SeatConfig& seat) {
    return std::visit(
        [](const auto& alternative) -> const char* {
            using T = std::decay_t<decltype(alternative)>;
            if constexpr (std::is_same_v<T, FixedSpreadMakerConfig>) {
                return "fixed_spread_maker";
            } else if constexpr (std::is_same_v<T, InformedTraderConfig>) {
                return "informed_trader";
            } else if constexpr (std::is_same_v<T, InstitutionalTraderConfig>) {
                return "institutional_trader";
            } else if constexpr (std::is_same_v<T, CompetitiveDealerConfig>) {
                return "competitive_dealer";
            } else {
                static_assert(sizeof(T) == 0, "seatTypeName: unhandled SeatConfig alternative");
            }
        },
        seat);
}

}  // namespace

std::uint64_t fnv1a64(std::string_view bytes) noexcept {
    std::uint64_t hash = 0xcbf29ce484222325ULL;
    for (const char c : bytes) {
        hash ^= static_cast<std::uint64_t>(static_cast<unsigned char>(c));
        hash *= 0x100000001b3ULL;
    }
    return hash;
}

std::string hex16(std::uint64_t value) {
    static constexpr std::string_view kDigits = "0123456789abcdef";
    std::string text(16, '0');
    for (std::size_t i = 16; i-- > 0;) {
        text[i] = kDigits[static_cast<std::size_t>(value & 0xFU)];
        value >>= 4U;
    }
    return text;
}

std::string configHash(const Config& config) {
    Config zeroed = config;
    zeroed.run.seed = 0;
    return hex16(fnv1a64(io::toJson(zeroed)));
}

std::string formatDouble(double value) {
    std::string text;
    appendDouble(text, value);
    return text;
}

std::string_view statusName(EngineStatus status) noexcept {
    return status == EngineStatus::Running ? "running" : "ledger_overflow";
}

CsvFullSink::CsvFullSink(std::ostream& market, std::ostream& agents, std::ostream& trades,
                         std::ostream& parents)
    : market_(market), agents_(agents), trades_(trades), parents_(parents) {
    market_ << kMarketHeader;
    agents_ << kAgentsHeader;
    trades_ << kTradesHeader;
    parents_ << kParentsHeader;
}

void CsvFullSink::onStep(const StepSnapshot& s) {
    line_.clear();
    appendInt(line_, s.step);
    line_ += ',';
    appendDouble(line_, s.fundamental);
    line_ += ',';
    line_ += regimeName(s.regime);
    line_ += ',';
    appendOptionalInt(line_, s.best_bid);
    line_ += ',';
    appendOptionalInt(line_, s.best_ask);
    line_ += ',';
    if (s.best_bid.has_value() && s.best_ask.has_value()) {
        appendDouble(line_, (static_cast<double>(*s.best_bid) + static_cast<double>(*s.best_ask)) / 2.0);
        line_ += ',';
        appendInt(line_, *s.best_ask - *s.best_bid);
    } else {
        line_ += ',';
    }
    line_ += ',';
    appendDouble(line_, s.reference_price);
    line_ += ',';
    appendInt(line_, s.bid_depth);
    line_ += ',';
    appendInt(line_, s.ask_depth);
    line_ += ',';
    appendInt(line_, s.trades);
    line_ += ',';
    appendInt(line_, s.volume);
    line_ += ',';
    appendDouble(line_, s.pre_arrival_ref);
    line_ += '\n';
    market_ << line_;

    for (const AgentState& a : s.agents) {
        line_.clear();
        appendInt(line_, s.step);
        line_ += ',';
        appendInt(line_, a.agent.value);
        line_ += ',';
        appendInt(line_, a.inventory);
        line_ += ',';
        appendInt(line_, a.cash);
        line_ += ',';
        appendDouble(line_, a.pnl_mid);
        line_ += ',';
        appendDouble(line_, a.pnl_fund);
        line_ += ',';
        appendInt(line_, a.volume);
        line_ += ',';
        appendInt(line_, a.fills);
        line_ += '\n';
        agents_ << line_;
    }

    for (const TradeRecord& t : s.trade_records) {
        line_.clear();
        appendInt(line_, s.step);
        line_ += ',';
        appendInt(line_, t.seq);
        line_ += ',';
        appendInt(line_, t.price);
        line_ += ',';
        appendInt(line_, t.qty);
        line_ += ',';
        line_ += sideName(t.aggressor);
        line_ += ',';
        appendInt(line_, t.resting_agent.value);
        line_ += ',';
        appendInt(line_, t.incoming_agent.value);
        line_ += '\n';
        trades_ << line_;
    }

    for (const ParentRecord& p : s.parent_records) {
        line_.clear();
        appendInt(line_, p.agent.value);
        line_ += ',';
        appendInt(line_, p.start_step);
        line_ += ',';
        appendInt(line_, p.end_step);
        line_ += ',';
        line_ += sideName(p.side);
        line_ += ',';
        appendInt(line_, p.parent_qty);
        line_ += ',';
        appendInt(line_, p.filled_qty);
        line_ += ',';
        appendInt(line_, p.filled_notional);
        line_ += ',';
        appendDouble(line_, p.arrival_reference);
        line_ += ',';
        appendInt(line_, p.unfilledQty());
        line_ += '\n';
        parents_ << line_;
    }
}

FanOutSink::FanOutSink(std::initializer_list<StepSink*> sinks) : sinks_(sinks) {}

void FanOutSink::onStep(const StepSnapshot& snapshot) {
    for (StepSink* sink : sinks_) {
        sink->onStep(snapshot);
    }
}

EdgeAccumulator::EdgeAccumulator(double opening_fundamental)
    : previous_fundamental_(opening_fundamental) {}

void EdgeAccumulator::onStep(const StepSnapshot& snapshot) {
    const std::size_t n = snapshot.agents.size();
    if (edges_.empty()) {
        edges_.assign(n, AgentEdge{});
        previous_inventory_.assign(n, 0);
    }
    if (n != edges_.size()) {
        consistent_ = false;  // not an assert: it must hold in release builds too
        return;
    }
    for (const TradeRecord& t : snapshot.trade_records) {
        if (t.incoming_agent.value >= n || t.resting_agent.value >= n) {
            consistent_ = false;
            return;  // nothing of this step is accumulated
        }
    }

    // Inventory term: the inventory held going into this step against this step's move of V.
    const double move = snapshot.fundamental - previous_fundamental_;
    for (std::size_t i = 0; i < n; ++i) {
        edges_[i].agent = snapshot.agents[i].agent;
        edges_[i].inventory_fund += static_cast<double>(previous_inventory_[i]) * move;
        previous_inventory_[i] = snapshot.agents[i].inventory;
    }
    previous_fundamental_ = snapshot.fundamental;

    // Edge: every trade of the step is marked against this step's V.
    for (const TradeRecord& t : snapshot.trade_records) {
        const double sign_incoming = t.aggressor == Side::Buy ? 1.0 : -1.0;
        const double value =
            static_cast<double>(t.qty) * (snapshot.fundamental - static_cast<double>(t.price));
        edges_[t.incoming_agent.value].edge_fund += sign_incoming * value;
        edges_[t.resting_agent.value].edge_fund -= sign_incoming * value;
    }
}

void writeSummaryHeader(std::ostream& out) {
    out << kSummaryHeader;
}

bool writeSummaryRows(std::ostream& out, std::uint64_t seed, const SummaryAccumulator& summary,
                      const EdgeAccumulator& edge, EngineStatus status) {
    if (!edge.consistent() || edge.edges().size() != summary.summaries().size()) {
        return false;
    }
    std::string line;
    for (std::size_t i = 0; i < summary.summaries().size(); ++i) {
        const AgentSummary& a = summary.summaries()[i];
        const AgentEdge& e = edge.edges()[i];
        line.clear();
        appendInt(line, seed);
        line += ',';
        appendInt(line, a.agent.value);
        line += ',';
        appendInt(line, a.final_inventory);
        line += ',';
        appendInt(line, a.final_cash);
        line += ',';
        appendDouble(line, a.final_pnl_mid);
        line += ',';
        appendDouble(line, a.final_pnl_fund);
        line += ',';
        appendDouble(line, a.max_drawdown_fund);
        line += ',';
        appendDouble(line, a.mean_sq_inventory);
        line += ',';
        appendInt(line, a.volume);
        line += ',';
        appendInt(line, a.fills);
        line += ',';
        appendInt(line, summary.steps());
        line += ',';
        line += statusName(status);
        line += ',';
        appendDouble(line, e.edge_fund);
        line += ',';
        appendDouble(line, e.inventory_fund);
        line += '\n';
        out << line;
    }
    return true;
}

std::string runMetaJson(const RunMetaInput& input) {
    using Json = nlohmann::ordered_json;
    Json meta = Json::object();
    meta["seed"] = input.config.run.seed;
    meta["steps_requested"] = input.config.run.steps;
    meta["steps_completed"] = input.steps_completed;
    meta["status"] = std::string(statusName(input.status));
    meta["log"] = std::string(input.log);
    meta["config"] = Json::parse(io::toJson(input.config));
    meta["config_hash"] = configHash(input.config);
    meta["git_commit"] = std::string(input.git_commit);
    meta["version"] = std::string(input.version);

    Json seats = Json::array();
    for (std::size_t i = 0; i < input.config.seats.size(); ++i) {
        Json seat = Json::object();
        seat["agent"] = i + 1;
        seat["type"] = seatTypeName(input.config.seats[i]);
        seats.push_back(std::move(seat));
    }
    meta["seats"] = std::move(seats);

    const EngineStats& s = input.stats;
    Json stats = Json::object();
    stats["orders_submitted"] = s.orders_submitted;
    stats["trades"] = s.trades;
    stats["noise_orders"] = s.noise_orders;
    stats["noise_dropped_price"] = s.noise_dropped_price;
    stats["noise_expired"] = s.noise_expired;
    stats["rejected_orders"] = s.rejected_orders;
    stats["rejected_cancels"] = s.rejected_cancels;
    stats["maker_marketable"] = s.maker_marketable;
    meta["stats"] = std::move(stats);

    if (!input.dealers.empty()) {
        Json dealers = Json::array();
        for (const DealerSeatReport& report : input.dealers) {
            const DealerDiagnostics& d = report.diagnostics;
            Json dealer = Json::object();
            dealer["seat_index"] = report.seat_index;
            dealer["agent_id"] = report.agent_id;
            dealer["floor_violations"] = d.floor_violations;
            dealer["steps_acted"] = d.steps_acted;
            dealer["steps_quoted"] = d.steps_quoted;
            dealer["floor_binding_share"] = d.floor_binding_share;
            dealer["fallback_share"] = d.fallback_share;
            dealer["limit_binding_share"] = d.limit_binding_share;
            dealer["fractional_shift_share"] = d.fractional_shift_share;
            dealer["small_rival_share"] = d.small_rival_share;
            dealer["sigma_mean"] = d.sigma_mean;
            dealer["kappa_q05"] = quantile(d.kappa_samples, 0.05);
            dealer["kappa_q50"] = quantile(d.kappa_samples, 0.5);
            dealer["kappa_q95"] = quantile(d.kappa_samples, 0.95);
            dealer["abs_shift_q05"] = quantile(d.abs_shift_samples, 0.05);
            dealer["abs_shift_q50"] = quantile(d.abs_shift_samples, 0.5);
            dealer["abs_shift_q95"] = quantile(d.abs_shift_samples, 0.95);
            if (d.raw_markout_mean_after_burnin.has_value()) {
                dealer["raw_markout_mean_after_burnin"] = *d.raw_markout_mean_after_burnin;
            } else {
                dealer["raw_markout_mean_after_burnin"] = nullptr;
            }
            dealer["burnin_shares"] = report.burnin_shares;
            dealer["estimators_consistent"] = report.estimators_consistent;
            dealer["builder_violations"] = d.builder_violations;
            dealers.push_back(std::move(dealer));
        }
        meta["dealers"] = std::move(dealers);
    }

    return meta.dump(2) + "\n";
}

}  // namespace equilibrium::runner
