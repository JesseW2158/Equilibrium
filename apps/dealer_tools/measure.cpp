#include "measure.hpp"

#include <nlohmann/json.hpp>

#include <charconv>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <optional>
#include <ostream>
#include <string>
#include <system_error>
#include <vector>

#include "equilibrium/agent.hpp"
#include "equilibrium/dealer/estimators.hpp"
#include "equilibrium/types.hpp"
#include "shadow.hpp"

namespace equilibrium::dealer_tools {

namespace {

namespace fs = std::filesystem;

constexpr int kExitUsage = 2;

constexpr std::uint64_t kReservedFirst = 50'000;
constexpr std::uint64_t kReservedLast = 59'999;
constexpr std::uint64_t kTestSeedFirst = 1'000'000;
constexpr std::uint64_t kPlumbingFirst = 1'900;
constexpr std::uint64_t kPlumbingLast = 1'999;
constexpr std::uint64_t kGateFirst = 51'000;
constexpr std::uint64_t kGateLast = 51'199;

constexpr std::string_view kUsage =
    "Usage: dealer_tools measure --run-dir <dir> --seed <s> [--h 10] [--w 10]\n"
    "                            [--burn-in-from 501] [--volume-memory 1000]\n"
    "                            [--gate --expect-config-hash HEX | --plumbing]\n"
    "Reads market.csv (with pre_arrival_ref), trades.csv and run_meta.json of one seed of a\n"
    "--log full run and writes one JSON line of sufficient statistics. Runs no simulation.\n"
    "Seeds 50000-59999 and >= 1000000 are refused (exit code 2), except that --gate (which needs\n"
    "--expect-config-hash) accepts only 51000-51199 and only that config hash. Outside --gate a\n"
    "run dir with a dealer seat needs --plumbing and a seed in 1900-1999.\n";

struct Failure {
    std::string message;
};

struct Options {
    fs::path run_dir;
    std::uint64_t seed = 0;
    bool have_dir = false;
    bool have_seed = false;
    std::int64_t h = 10;
    std::int64_t w = 10;
    std::int64_t burn_in_from = 501;
    double volume_memory = 1000.0;
    bool gate = false;
    bool plumbing = false;
    std::string expect_hash;
    bool have_hash = false;
};

template <typename T>
bool parseNumber(std::string_view text, T& value) {
    const char* first = text.data();
    const char* last = first + text.size();
    const auto result = std::from_chars(first, last, value);
    return result.ec == std::errc{} && result.ptr == last;
}

// Parses the arguments after "measure". Returns a message on error.
std::optional<Failure> parseOptions(std::span<const std::string_view> args, Options& options) {
    for (std::size_t i = 0; i < args.size(); ++i) {
        const std::string_view flag = args[i];
        if (flag == "--gate") {
            options.gate = true;
            continue;
        }
        if (flag == "--plumbing") {
            options.plumbing = true;
            continue;
        }
        if (i + 1 >= args.size()) {
            return Failure{"missing value for " + std::string(flag)};
        }
        const std::string_view value = args[++i];
        bool ok = true;
        if (flag == "--run-dir") {
            options.run_dir = fs::path(std::string(value));
            options.have_dir = true;
        } else if (flag == "--seed") {
            ok = parseNumber(value, options.seed);
            options.have_seed = ok;
        } else if (flag == "--h") {
            ok = parseNumber(value, options.h);
        } else if (flag == "--w") {
            ok = parseNumber(value, options.w);
        } else if (flag == "--burn-in-from") {
            ok = parseNumber(value, options.burn_in_from);
        } else if (flag == "--volume-memory") {
            ok = parseNumber(value, options.volume_memory);
        } else if (flag == "--expect-config-hash") {
            options.expect_hash = std::string(value);
            options.have_hash = !options.expect_hash.empty();
            ok = options.have_hash;
        } else {
            return Failure{"unknown argument: " + std::string(flag)};
        }
        if (!ok) {
            return Failure{"bad value for " + std::string(flag) + ": " + std::string(value)};
        }
    }
    if (!options.have_dir) {
        return Failure{"--run-dir is required"};
    }
    if (!options.have_seed) {
        return Failure{"--seed is required"};
    }
    if (options.gate != options.have_hash) {
        return Failure{"--gate and --expect-config-hash are required together"};
    }
    if (options.gate && options.plumbing) {
        return Failure{"--gate and --plumbing exclude each other"};
    }
    if (options.h < 1 || options.w < 1) {
        return Failure{"--h and --w must be >= 1"};
    }
    if (!(options.volume_memory >= 1.0) || !std::isfinite(options.volume_memory)) {
        return Failure{"--volume-memory must be a finite number >= 1"};
    }
    return std::nullopt;
}

bool seedRefused(std::uint64_t seed, bool gate) {
    if (seed >= kTestSeedFirst) {
        return true;
    }
    if (gate) {
        return seed < kGateFirst || seed > kGateLast;
    }
    return (seed >= kReservedFirst && seed <= kReservedLast);
}

bool readFile(const fs::path& path, std::string& text) {
    std::ifstream in(path, std::ios::binary);
    if (!in) {
        return false;
    }
    text.assign(std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>());
    return !in.bad();
}

std::vector<std::string_view> splitLines(const std::string& text) {
    std::vector<std::string_view> lines;
    std::size_t start = 0;
    while (start < text.size()) {
        std::size_t end = text.find('\n', start);
        if (end == std::string::npos) {
            end = text.size();
        }
        std::string_view line(text.data() + start, end - start);
        if (!line.empty() && line.back() == '\r') {
            line.remove_suffix(1);
        }
        if (!line.empty()) {
            lines.push_back(line);
        }
        start = end + 1;
    }
    return lines;
}

std::vector<std::string_view> splitFields(std::string_view line) {
    std::vector<std::string_view> fields;
    std::size_t start = 0;
    while (true) {
        const std::size_t pos = line.find(',', start);
        if (pos == std::string_view::npos) {
            fields.push_back(line.substr(start));
            return fields;
        }
        fields.push_back(line.substr(start, pos - start));
        start = pos + 1;
    }
}

std::optional<std::size_t> columnOf(const std::vector<std::string_view>& header,
                                    std::string_view name) {
    for (std::size_t i = 0; i < header.size(); ++i) {
        if (header[i] == name) {
            return i;
        }
    }
    return std::nullopt;
}

struct Tape {
    std::vector<double> ref;  // ref[t] for t = 1..T; ref[0] unused
    std::vector<std::int64_t> trade_counts;  // market.csv's trades of step t, index t
    std::vector<PublicTrade> trades;
    std::vector<double> buy;   // aggressor volume by step, index t
    std::vector<double> sell;
    std::int64_t steps = 0;
};

// What run_meta.json says about the run.
struct Meta {
    std::uint64_t seed = 0;
    std::string config_hash;
    bool has_dealer_seat = false;
    std::uint64_t steps = 0;   // steps_completed, equal to steps_requested
    std::uint64_t trades = 0;  // stats.trades
};

// The member `key` of `object`, which must be written as a non-negative integer: get<> would
// convert a float or a negative number, and a float out of range is undefined behaviour.
std::optional<Failure> readCount(const nlohmann::json& object, const char* key,
                                 std::uint64_t& value) {
    const auto& member = object.at(key);
    if (!member.is_number_unsigned()) {
        return Failure{std::string(key) + " is not a non-negative integer"};
    }
    value = member.get<std::uint64_t>();
    return std::nullopt;
}

// The seats of the resolved config decide whether the run has a dealer. The "dealers"
// diagnostics must match them: one entry per dealer seat, none without one.
std::optional<Failure> readDealerSeats(const nlohmann::json& meta, bool& has_dealer_seat) {
    const auto& seats = meta.at("config").at("seats");
    if (!seats.is_array()) {
        return Failure{"config.seats is not an array"};
    }
    std::size_t dealer_seats = 0;
    for (const auto& seat : seats) {
        if (seat.at("type").get<std::string>() == "competitive_dealer") {
            ++dealer_seats;
        }
    }
    const auto dealers = meta.find("dealers");
    const bool match = dealers == meta.end()
                           ? dealer_seats == 0
                           : dealers->is_array() && dealers->size() == dealer_seats;
    if (!match) {
        return Failure{"dealers does not have one entry per competitive_dealer seat of config"};
    }
    has_dealer_seat = dealer_seats > 0;
    return std::nullopt;
}

// Reads run_meta.json. Only a completed --log full run is accepted: the other files of
// anything else do not hold the whole run.
std::optional<Failure> readMeta(const std::string& text, Meta& out) {
    try {
        const auto meta = nlohmann::json::parse(text);
        if (auto failure = readCount(meta, "seed", out.seed)) {
            return failure;
        }
        out.config_hash = meta.at("config_hash").get<std::string>();
        if (auto failure = readDealerSeats(meta, out.has_dealer_seat)) {
            return failure;
        }
        if (meta.at("status").get<std::string>() != "running") {
            return Failure{"status is not \"running\": the run did not complete"};
        }
        if (meta.at("log").get<std::string>() != "full") {
            return Failure{"log is not \"full\""};
        }
        std::uint64_t requested = 0;
        if (auto failure = readCount(meta, "steps_requested", requested)) {
            return failure;
        }
        if (auto failure = readCount(meta, "steps_completed", out.steps)) {
            return failure;
        }
        if (out.steps != requested) {
            return Failure{"steps_completed is not steps_requested"};
        }
        if (auto failure = readCount(meta.at("stats"), "trades", out.trades)) {
            return failure;
        }
    } catch (const nlohmann::json::exception& e) {
        return Failure{e.what()};
    }
    return std::nullopt;
}

// market.csv: steps 1..T in order, with trades and pre_arrival_ref.
std::optional<Failure> loadMarket(const fs::path& path, Tape& tape) {
    std::string text;
    if (!readFile(path, text)) {
        return Failure{"cannot read " + path.string()};
    }
    const auto lines = splitLines(text);
    if (lines.empty()) {
        return Failure{path.string() + " is empty"};
    }
    const auto header = splitFields(lines[0]);
    const auto step_col = columnOf(header, "step");
    const auto ref_col = columnOf(header, "pre_arrival_ref");
    const auto trades_col = columnOf(header, "trades");
    if (!ref_col.has_value()) {
        return Failure{path.string() +
                       " has no pre_arrival_ref column (run the runner of Phase 4b with --log full)"};
    }
    if (!step_col.has_value() || !trades_col.has_value()) {
        return Failure{path.string() + " has no step or no trades column"};
    }
    tape.ref.assign(1, 0.0);
    tape.trade_counts.assign(1, 0);
    for (std::size_t row = 1; row < lines.size(); ++row) {
        const auto fields = splitFields(lines[row]);
        if (fields.size() != header.size()) {
            return Failure{path.string() + ": wrong field count at line " +
                           std::to_string(row + 1)};
        }
        std::int64_t step = 0;
        double ref = 0.0;
        if (!parseNumber(fields[*step_col], step) || !parseNumber(fields[*ref_col], ref) ||
            !std::isfinite(ref)) {
            return Failure{path.string() + ": bad step or pre_arrival_ref at line " +
                           std::to_string(row + 1)};
        }
        if (step != static_cast<std::int64_t>(row)) {
            return Failure{path.string() + ": steps are not 1, 2, 3, ... at line " +
                           std::to_string(row + 1)};
        }
        std::int64_t trades = 0;
        if (!parseNumber(fields[*trades_col], trades)) {
            return Failure{path.string() + ": bad trades at line " + std::to_string(row + 1)};
        }
        tape.ref.push_back(ref);
        tape.trade_counts.push_back(trades);
    }
    tape.steps = static_cast<std::int64_t>(tape.ref.size()) - 1;
    if (tape.steps < 1) {
        return Failure{path.string() + " has no step rows"};
    }
    return std::nullopt;
}

// trades.csv: step, seq, price, qty, aggressor; steps nondecreasing and within 1..T, seq
// 1, 2, 3, ..., price and qty within the core's bounds, and as many rows in each step as
// market.csv counts.
std::optional<Failure> loadTrades(const fs::path& path, Tape& tape) {
    std::string text;
    if (!readFile(path, text)) {
        return Failure{"cannot read " + path.string()};
    }
    const auto lines = splitLines(text);
    if (lines.empty()) {
        return Failure{path.string() + " is empty"};
    }
    const auto header = splitFields(lines[0]);
    const auto step_col = columnOf(header, "step");
    const auto seq_col = columnOf(header, "seq");
    const auto price_col = columnOf(header, "price");
    const auto qty_col = columnOf(header, "qty");
    const auto side_col = columnOf(header, "aggressor");
    if (!step_col || !seq_col || !price_col || !qty_col || !side_col) {
        return Failure{path.string() + " lacks one of step, seq, price, qty, aggressor"};
    }
    const auto count = static_cast<std::size_t>(tape.steps) + 1;
    tape.buy.assign(count, 0.0);
    tape.sell.assign(count, 0.0);
    std::vector<std::int64_t> rows(count, 0);
    std::int64_t last_step = 0;
    for (std::size_t row = 1; row < lines.size(); ++row) {
        const auto fields = splitFields(lines[row]);
        const std::string where = path.string() + " line " + std::to_string(row + 1);
        if (fields.size() != header.size()) {
            return Failure{where + ": wrong field count"};
        }
        PublicTrade trade;
        if (!parseNumber(fields[*step_col], trade.step) || !parseNumber(fields[*seq_col], trade.seq) ||
            !parseNumber(fields[*price_col], trade.price) ||
            !parseNumber(fields[*qty_col], trade.qty)) {
            return Failure{where + ": bad number"};
        }
        if (fields[*side_col] == "buy") {
            trade.aggressor = Side::Buy;
        } else if (fields[*side_col] == "sell") {
            trade.aggressor = Side::Sell;
        } else {
            return Failure{where + ": aggressor is neither buy nor sell"};
        }
        if (trade.step < 1 || trade.step > tape.steps || trade.step < last_step) {
            return Failure{where + ": step out of range or out of order"};
        }
        if (trade.seq != tape.trades.size() + 1) {
            return Failure{where + ": seq is not 1, 2, 3, ..."};
        }
        if (trade.price < kMinPriceTicks || trade.price > kMaxPriceTicks ||
            trade.qty < kMinOrderQty || trade.qty > kMaxOrderQty) {
            return Failure{where + ": price or qty out of bounds"};
        }
        last_step = trade.step;
        const auto idx = static_cast<std::size_t>(trade.step);
        ++rows[idx];
        (trade.aggressor == Side::Buy ? tape.buy : tape.sell)[idx] +=
            static_cast<double>(trade.qty);
        tape.trades.push_back(trade);
    }
    for (std::size_t t = 1; t < count; ++t) {
        if (rows[t] != tape.trade_counts[t]) {
            return Failure{path.string() + ": step " + std::to_string(t) + " has " +
                           std::to_string(rows[t]) + " trades, market.csv counts " +
                           std::to_string(tape.trade_counts[t])};
        }
    }
    return std::nullopt;
}

struct ASums {
    std::int64_t obs_count = 0;
    double sum_value_shares = 0.0;
    double sum_shares = 0.0;
    double burnin_sum_value_shares = 0.0;
    double burnin_sum_shares = 0.0;
};

// Feeds steps 1..last_step to a fresh estimator (prior 0) and sums its observation stream.
ASums replayAdverseSelection(const Tape& tape, const Options& options, std::int64_t last_step,
                             bool& consistent) {
    AdverseSelectionEstimator estimator(options.h, 0.0, options.volume_memory,
                                        options.burn_in_from);
    ASums sums;
    for (std::int64_t t = 1; t <= last_step; ++t) {
        const auto idx = static_cast<std::size_t>(t);
        for (const Observation& ob :
             estimator.feedStep(t, tape.buy[idx], tape.sell[idx], tape.ref[idx])) {
            ++sums.obs_count;
            sums.sum_value_shares += ob.value * ob.shares;
            sums.sum_shares += ob.shares;
            if (ob.step >= options.burn_in_from) {
                sums.burnin_sum_value_shares += ob.value * ob.shares;
                sums.burnin_sum_shares += ob.shares;
            }
        }
    }
    consistent = estimator.consistent();
    return sums;
}

nlohmann::ordered_json toJson(const ASums& s) {
    nlohmann::ordered_json j = nlohmann::ordered_json::object();
    j["obs_count"] = s.obs_count;
    j["sum_value_shares"] = s.sum_value_shares;
    j["sum_shares"] = s.sum_shares;
    j["burnin_sum_value_shares"] = s.burnin_sum_value_shares;
    j["burnin_sum_shares"] = s.burnin_sum_shares;
    return j;
}

int measure(std::span<const std::string_view> args, std::ostream& out, std::ostream& err) {
    Options options;
    if (const auto failure = parseOptions(args, options)) {
        err << "dealer_tools: " << failure->message << '\n' << kUsage;
        return kExitUsage;
    }
    if (seedRefused(options.seed, options.gate)) {
        err << "dealer_tools: seed " << options.seed
            << (options.gate ? " is outside the gate window 51000-51199; refused\n"
                             : " is reserved (50000-59999) or a test seed (>= 1000000); refused\n");
        return kExitUsage;
    }

    // run_meta.json: the seed it records must be the one asked for.
    std::string meta_text;
    if (!readFile(options.run_dir / "run_meta.json", meta_text)) {
        err << "dealer_tools: cannot read " << (options.run_dir / "run_meta.json").string() << '\n';
        return kExitUsage;
    }
    Meta meta;
    if (const auto failure = readMeta(meta_text, meta)) {
        err << "dealer_tools: run_meta.json: " << failure->message << '\n';
        return kExitUsage;
    }
    if (!options.gate && meta.has_dealer_seat &&
        !(options.plumbing && options.seed >= kPlumbingFirst && options.seed <= kPlumbingLast)) {
        err << "dealer_tools: run_meta.json has a dealer seat; outside --gate that needs "
               "--plumbing and a seed in 1900-1999; refused\n";
        return kExitUsage;
    }
    if (options.gate && meta.config_hash != options.expect_hash) {
        err << "dealer_tools: run_meta.json config_hash " << meta.config_hash
            << " is not the expected " << options.expect_hash << "; refused\n";
        return kExitUsage;
    }
    if (meta.seed != options.seed) {
        err << "dealer_tools: run_meta.json records seed " << meta.seed << ", not " << options.seed
            << '\n';
        return kExitUsage;
    }

    Tape tape;
    if (const auto failure = loadMarket(options.run_dir / "market.csv", tape)) {
        err << "dealer_tools: " << failure->message << '\n';
        return kExitUsage;
    }
    if (const auto failure = loadTrades(options.run_dir / "trades.csv", tape)) {
        err << "dealer_tools: " << failure->message << '\n';
        return kExitUsage;
    }
    const std::int64_t steps = tape.steps;
    if (static_cast<std::uint64_t>(steps) != meta.steps || tape.trades.size() != meta.trades) {
        err << "dealer_tools: market.csv has " << steps << " steps and trades.csv "
            << tape.trades.size() << " trades, run_meta.json counts " << meta.steps << " and "
            << meta.trades << '\n';
        return kExitUsage;
    }

    // OLS sums: OFI_w(t) from trades of steps < t only, paired with ref[t + h] - ref[t].
    OrderFlowImbalance ofi(options.w);
    std::size_t next_trade = 0;
    std::int64_t n = 0;
    double sx = 0.0;
    double sy = 0.0;
    double sxx = 0.0;
    double sxy = 0.0;
    double syy = 0.0;
    // steps - h cannot overflow (both are positive); t + h could.
    for (std::int64_t t = 1; t <= steps - options.h; ++t) {
        while (next_trade < tape.trades.size() && tape.trades[next_trade].step < t) {
            ofi.add(tape.trades[next_trade++]);
        }
        const double x = ofi.value(t);
        const double y = tape.ref[static_cast<std::size_t>(t + options.h)] -
                         tape.ref[static_cast<std::size_t>(t)];
        ++n;
        sx += x;
        sy += y;
        sxx += x * x;
        sxy += x * y;
        syy += y * y;
    }

    // Volatility prior: squares of the first differences, and the estimator's flag.
    VolatilityEstimator volatility(1.0, 100.0);
    std::int64_t sigma_n = 0;
    double sigma_sum_sq = 0.0;
    for (std::int64_t t = 2; t <= steps; ++t) {
        const double diff =
            tape.ref[static_cast<std::size_t>(t)] - tape.ref[static_cast<std::size_t>(t - 1)];
        volatility.update(diff);
        ++sigma_n;
        sigma_sum_sq += diff * diff;
    }

    bool as_consistent = true;
    bool as_dealer_consistent = true;
    const ASums full = replayAdverseSelection(tape, options, steps, as_consistent);
    const ASums dealer = replayAdverseSelection(tape, options, steps - 1, as_dealer_consistent);

    using Json = nlohmann::ordered_json;
    Json j = Json::object();
    j["seed"] = options.seed;
    j["config_hash"] = meta.config_hash;
    j["steps"] = steps;
    j["h"] = options.h;
    j["w"] = options.w;
    j["burn_in_from"] = options.burn_in_from;
    j["volume_memory"] = options.volume_memory;
    Json ols = Json::object();
    ols["n"] = n;
    ols["sx"] = sx;
    ols["sy"] = sy;
    ols["sxx"] = sxx;
    ols["sxy"] = sxy;
    ols["syy"] = syy;
    j["ols"] = std::move(ols);
    Json sigma = Json::object();
    sigma["n"] = sigma_n;
    sigma["sum_sq"] = sigma_sum_sq;
    j["sigma"] = std::move(sigma);
    j["a"] = toJson(full);
    j["a_dealer_timing"] = toJson(dealer);
    j["ofi_consistent"] = ofi.consistent();
    j["volatility_consistent"] = volatility.consistent();
    j["adverse_selection_consistent"] = as_consistent && as_dealer_consistent;
    out << j.dump() << '\n';
    out.flush();  // a buffered write can fail only here
    if (!out) {
        err << "dealer_tools: cannot write the result\n";
        return kExitUsage;
    }
    return 0;
}

}  // namespace

int run(std::span<const std::string_view> args, std::ostream& out, std::ostream& err) {
    if (args.empty()) {
        err << "dealer_tools: a subcommand is required\n" << kUsage;
        return kExitUsage;
    }
    if (args[0] == "--help" || args[0] == "-h") {
        out << kUsage;
        return 0;
    }
    if (args[0] == "measure") {
        return measure(args.subspan(1), out, err);
    }
    if (args[0] == "shadow") {
        return runShadowCommand(args.subspan(1), out, err);
    }
    err << "dealer_tools: unknown subcommand: " << args[0] << '\n' << kUsage;
    return kExitUsage;
}

}  // namespace equilibrium::dealer_tools
