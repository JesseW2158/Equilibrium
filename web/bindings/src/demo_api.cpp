#include "equilibrium_web/demo_api.hpp"

#include <utility>

#include "equilibrium/learn/run.hpp"
#include "equilibrium_io/config_json.hpp"
#include "json_util.hpp"

namespace equilibrium::web {

namespace {

using detail::Errors;
using detail::Json;
using OrderedJson = nlohmann::ordered_json;

std::string text(const OrderedJson& json) {
    return json.dump(-1, ' ', false, OrderedJson::error_handler_t::replace);
}

std::string errorReply(const Errors& errors) {
    OrderedJson list = OrderedJson::array();
    for (const ConfigError& error : errors) {
        list.push_back({{"field", error.field}, {"message", error.message}});
    }
    return text({{"errors", std::move(list)}});
}

std::string errorReply(const char* field, const char* message) {
    return errorReply(Errors{{field, message}});
}

constexpr const char* kNotLoaded = "no data is loaded";
constexpr const char* kNoRun = "no live run";

// The "seats" of a config as io::toJson writes them: the one place type names come from.
OrderedJson seatsOf(const Config& config) {
    OrderedJson json = OrderedJson::parse(io::toJson(config), nullptr, false);
    const auto seats = json.find("seats");
    return seats == json.end() ? OrderedJson::array() : std::move(*seats);
}

// The "market", "volatility" and "seed" of a request whose keys are checked.
RunRequest readRun(const Json& json, Errors& errors) {
    RunRequest request;
    const Json& market = *json.find("market");
    if (market.is_string()) {
        request.market = market.get_ref<const std::string&>();
    } else {
        errors.push_back({"market", "expected a string"});
    }
    const Json& volatility = *json.find("volatility");
    if (volatility.is_number()) {
        request.volatility = volatility.get<double>();
    } else {
        errors.push_back({"volatility", "expected a number"});
    }
    const Json& seed = *json.find("seed");
    if (seed.is_number_unsigned()) {
        request.seed = seed.get<std::uint64_t>();
    } else {
        errors.push_back({"seed", "expected a non-negative integer"});
    }
    return request;
}

OrderedJson toJson(const std::vector<SnapshotLevel>& levels) {
    OrderedJson out = OrderedJson::array();
    for (const SnapshotLevel& level : levels) {
        out.push_back(
            {{"price", level.price}, {"qty", level.qty}, {"followed_qty", level.followed_qty}});
    }
    return out;
}

OrderedJson toJson(const Snapshot& s) {
    OrderedJson tape = OrderedJson::array();
    for (const SnapshotTrade& t : s.tape) {
        tape.push_back({{"seq", t.trade.seq},
                        {"step", t.step},
                        {"price", t.trade.price},
                        {"qty", t.trade.qty},
                        {"aggressor", t.trade.aggressor == Side::Buy ? "buy" : "sell"},
                        {"resting_agent", t.trade.resting_agent.value},
                        {"incoming_agent", t.trade.incoming_agent.value}});
    }
    OrderedJson agents = OrderedJson::array();
    for (const AgentState& a : s.agents) {
        agents.push_back({{"agent", a.agent.value},
                          {"inventory", a.inventory},
                          {"cash", a.cash},
                          {"pnl_mid", a.pnl_mid},
                          {"pnl_fund", a.pnl_fund},
                          {"volume", a.volume},
                          {"fills", a.fills}});
    }
    return {{"step", s.step},
            {"total_steps", s.total_steps},
            {"status", s.status == EngineStatus::Running ? "running" : "halted"},
            {"diverged", s.diverged},
            {"fundamental", s.fundamental},
            {"reference_price", s.reference_price},
            {"regime", s.regime == Regime::Quiet ? "quiet" : "stressed"},
            {"followed", s.followed.value},
            {"bids", toJson(s.bids)},
            {"asks", toJson(s.asks)},
            {"tape", std::move(tape)},
            {"agents", std::move(agents)}};
}

}  // namespace

std::string DemoApi::load(std::string_view data_json) {
    DemoDataResult parsed = parseDemoData(data_json);
    if (!parsed.errors.empty()) {
        return errorReply(parsed.errors);
    }
    markets_ = std::move(parsed.markets);
    live_.reset();
    OrderedJson markets = OrderedJson::array();
    for (const DemoMarket& market : markets_) {
        OrderedJson types = OrderedJson::array({"noise"});
        for (const OrderedJson& seat : seatsOf(market.config)) {
            const auto type = seat.find("type");
            types.push_back(type == seat.end() ? OrderedJson() : *type);
        }
        markets.push_back({{"id", market.id}, {"agent_types", std::move(types)}});
    }
    return text({{"markets", std::move(markets)}});
}

std::string DemoApi::start(std::string_view request_json) {
    if (markets_.empty()) {
        return errorReply("", kNotLoaded);
    }
    Json json;
    Errors errors;
    constexpr std::string_view kKeys[] = {"market", "volatility", "seed", "followed"};
    if (!detail::parseObject(request_json, json, errors) ||
        !detail::checkKeys(json, "", kKeys, errors)) {
        return errorReply(errors);
    }
    const RunRequest request = readRun(json, errors);
    const Json& followed = *json.find("followed");
    if (!followed.is_number_unsigned()) {
        errors.push_back({"followed", "expected a non-negative integer"});
    }
    if (!errors.empty()) {
        return errorReply(errors);
    }
    const ResolvedRun resolved = resolveRun(markets_, request);
    if (!resolved.config) {
        return errorReply(resolved.errors);
    }
    const std::uint64_t agent = followed.get<std::uint64_t>();
    if (agent > resolved.config->seats.size()) {
        return errorReply("followed", "no such account");
    }
    live_ = std::make_unique<LiveSession>(*resolved.config);
    followed_ = AgentId{static_cast<std::uint32_t>(agent)};

    OrderedJson agents = OrderedJson::array({{{"agent", 0}, {"type", "noise"}}});
    for (const OrderedJson& seat : seatsOf(*resolved.config)) {
        OrderedJson info = {{"agent", agents.size()}};
        for (const auto& item : seat.items()) {
            info[item.key()] = item.value();
        }
        agents.push_back(std::move(info));
    }
    return text({{"agents", std::move(agents)}, {"snapshot", toJson(live_->snapshot(followed_))}});
}

std::string DemoApi::advance(std::int32_t steps) {
    if (!live_) {
        return errorReply("", markets_.empty() ? kNotLoaded : kNoRun);
    }
    live_->advance(steps);
    return text(toJson(live_->snapshot(followed_)));
}

std::string DemoApi::follow(std::uint32_t agent) {
    if (!live_) {
        return errorReply("", markets_.empty() ? kNotLoaded : kNoRun);
    }
    if (agent >= live_->accounts()) {
        return errorReply("agent", "no such account");
    }
    followed_ = AgentId{agent};
    return text(toJson(live_->snapshot(followed_)));
}

std::string DemoApi::runMarket(std::string_view request_json) const {
    if (markets_.empty()) {
        return errorReply("", kNotLoaded);
    }
    Json json;
    Errors errors;
    constexpr std::string_view kKeys[] = {"market", "volatility", "seed"};
    if (!detail::parseObject(request_json, json, errors) ||
        !detail::checkKeys(json, "", kKeys, errors)) {
        return errorReply(errors);
    }
    const RunRequest request = readRun(json, errors);
    if (!errors.empty()) {
        return errorReply(errors);
    }
    const ResolvedRun resolved = resolveRun(markets_, request);
    if (!resolved.config) {
        return errorReply(resolved.errors);
    }
    const RunOutcome run = runSummaries(*resolved.config);
    OrderedJson agents = OrderedJson::array();
    for (const AgentSummary& a : run.summaries) {
        agents.push_back({{"agent", a.agent.value},
                          {"final_inventory", a.final_inventory},
                          {"final_cash", a.final_cash},
                          {"final_pnl_mid", a.final_pnl_mid},
                          {"final_pnl_fund", a.final_pnl_fund},
                          {"max_drawdown_fund", a.max_drawdown_fund},
                          {"mean_sq_inventory", a.mean_sq_inventory},
                          {"volume", a.volume},
                          {"fills", a.fills},
                          {"edge_fund", a.edge_fund},
                          {"inventory_fund", a.inventory_fund}});
    }
    return text({{"seed", request.seed},
                 {"halted", run.status != EngineStatus::Running},
                 {"diverged", diverged(run)},
                 {"agents", std::move(agents)}});
}

}  // namespace equilibrium::web
