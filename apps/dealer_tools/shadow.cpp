#include "shadow.hpp"

#include <nlohmann/json.hpp>

#include <charconv>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <limits>
#include <optional>
#include <ostream>
#include <system_error>
#include <utility>
#include <variant>

#include "equilibrium_io/config_json.hpp"
#include "output.hpp"
#include "seed_manifest.hpp"

namespace equilibrium::dealer_tools {

namespace {

constexpr int kExitUsage = 2;
constexpr int kExitOverflow = 3;

constexpr std::string_view kUsage =
    "Usage: dealer_tools shadow --config <config.json> --dealer-params <dealer.json>\n"
    "                           --seeds <a>..<b> --steps <n> --out <file.jsonl>\n"
    "                           --focal-seat <k> [--floors <f1,f2,...>]\n"
    "Runs the config (no competitive_dealer seat; seat k, 0-based, a fixed_spread_maker) with\n"
    "the shadow strategies (placement x s x floors, floors 1,2,4,8 by default) evaluated beside\n"
    "seat k. The seeds must lie in one shadow interval of configs/seeds.json (exit code 2\n"
    "otherwise).\n";

QuoteConstants constantsOf(const CompetitiveDealerConfig& config) {
    QuoteConstants c;
    c.quote_qty = config.quote_qty;
    c.gamma = config.gamma;
    c.h = static_cast<double>(config.horizon_steps);
    c.default_markup = config.default_markup_ticks;
    c.inventory_limit = config.inventory_limit_shares;
    return c;
}

const char* placementName(Placement placement) noexcept {
    switch (placement) {
        case Placement::Improve:
            return "improve";
        case Placement::Join:
            return "join";
        case Placement::Behind:
            return "behind";
    }
    return "join";
}

bool sideDiffers(const std::optional<QuoteLevel>& a, const std::optional<QuoteLevel>& b) {
    if (a.has_value() != b.has_value()) {
        return true;
    }
    return a.has_value() && a->price != b->price;
}

template <typename T>
bool parseNumber(std::string_view text, T& value) {
    const char* first = text.data();
    const char* last = first + text.size();
    const auto result = std::from_chars(first, last, value);
    return result.ec == std::errc{} && result.ptr == last;
}

// Distinct non-negative integers in increasing order, comma separated.
bool parseFloors(std::string_view text, std::vector<int>& out) {
    out.clear();
    while (true) {
        const std::size_t comma = text.find(',');
        unsigned value = 0;  // unsigned: from_chars then refuses a sign
        if (!parseNumber(text.substr(0, comma), value) ||
            value > static_cast<unsigned>(std::numeric_limits<int>::max()) ||
            (!out.empty() && static_cast<int>(value) <= out.back())) {
            return false;
        }
        out.push_back(static_cast<int>(value));
        if (comma == std::string_view::npos) {
            return true;
        }
        text.remove_prefix(comma + 1);
    }
}

struct Options {
    std::string config_path;
    std::string dealer_path;
    std::string out_path;
    std::uint64_t first_seed = 0;
    std::uint64_t last_seed = 0;
    std::int64_t steps = 0;
    std::size_t focal = 0;
    std::vector<int> floors{kShadowDefaultFloors.begin(), kShadowDefaultFloors.end()};
    bool have_config = false;
    bool have_dealer = false;
    bool have_out = false;
    bool have_seeds = false;
    bool have_steps = false;
    bool have_focal = false;
};

// "" on success, else the message.
std::string parseOptions(std::span<const std::string_view> args, Options& o) {
    for (std::size_t i = 0; i < args.size(); ++i) {
        const std::string_view flag = args[i];
        if (i + 1 >= args.size()) {
            return "missing value for " + std::string(flag);
        }
        const std::string_view value = args[++i];
        bool ok = true;
        if (flag == "--config") {
            o.config_path = std::string(value);
            o.have_config = true;
        } else if (flag == "--dealer-params") {
            o.dealer_path = std::string(value);
            o.have_dealer = true;
        } else if (flag == "--out") {
            o.out_path = std::string(value);
            o.have_out = true;
        } else if (flag == "--seeds") {
            const std::size_t dots = value.find("..");
            ok = dots != std::string_view::npos &&
                 parseNumber(value.substr(0, dots), o.first_seed) &&
                 parseNumber(value.substr(dots + 2), o.last_seed) && o.first_seed <= o.last_seed;
            o.have_seeds = ok;
        } else if (flag == "--steps") {
            ok = parseNumber(value, o.steps) && o.steps >= 1;
            o.have_steps = ok;
        } else if (flag == "--focal-seat") {
            ok = parseNumber(value, o.focal);
            o.have_focal = ok;
        } else if (flag == "--floors") {
            ok = parseFloors(value, o.floors);
        } else {
            return "unknown argument: " + std::string(flag);
        }
        if (!ok) {
            return "bad value for " + std::string(flag) + ": " + std::string(value);
        }
    }
    if (!o.have_config || !o.have_dealer || !o.have_out || !o.have_seeds || !o.have_steps ||
        !o.have_focal) {
        return "--config, --dealer-params, --seeds, --steps, --out and --focal-seat are all "
               "required";
    }
    return "";
}

bool readText(const std::string& path, std::string& text) {
    std::ifstream in(path, std::ios::binary);
    if (!in) {
        return false;
    }
    text.assign(std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>());
    return !in.bad();
}

}  // namespace

std::vector<ShadowStrategy> shadowStrategies(std::span<const int> floors) {
    std::vector<ShadowStrategy> out;
    for (const Placement placement : {Placement::Improve, Placement::Join, Placement::Behind}) {
        for (const int s : {1, 4}) {
            for (const int f : floors) {
                out.push_back(ShadowStrategy{placement, s, f});
            }
        }
    }
    return out;
}

std::size_t shadowPairIndex(std::size_t i, std::size_t j, std::size_t n) noexcept {
    // Pairs before row i: i * (2n - i - 1) / 2, then the offset of j inside the row.
    return i * (2 * n - i - 1) / 2 + (j - i - 1);
}

bool shadowQuotesDiffer(const Quote& a, const Quote& b) noexcept {
    return sideDiffers(a.bid, b.bid) || sideDiffers(a.ask, b.ask);
}

ShadowEvaluator::ShadowEvaluator(const CompetitiveDealerConfig& dealer, double opening_price,
                                 std::span<const int> floors)
    : policy_(dealer, opening_price),
      builder_(constantsOf(dealer)),
      quote_qty_(dealer.quote_qty),
      strategies_(shadowStrategies(floors)),
      quotes_(strategies_.size()) {
    const std::size_t n = strategies_.size();
    for (auto& row : differ_) {
        row.assign(n * (n - 1) / 2, 0);
    }
}

void ShadowEvaluator::observe(const BookView& view) {
    accumulate(policy_.inputs(view, 0));
}

void ShadowEvaluator::accumulate(const QuoteInputs& base) {
    ++acts_;
    const std::size_t n = strategies_.size();
    for (std::size_t qi = 0; qi < kShadowQCount; ++qi) {
        QuoteInputs inputs = base;
        inputs.inventory = kShadowQLots[qi] * quote_qty_;
        for (std::size_t k = 0; k < n; ++k) {
            QuoteParams params;
            params.placement = strategies_[k].placement;
            params.skew_multiplier = static_cast<double>(strategies_[k].s);
            params.floor_multiplier = static_cast<double>(strategies_[k].f);
            quotes_[k] = builder_.build(inputs, params);
        }
        for (std::size_t i = 0; i < n; ++i) {
            for (std::size_t j = i + 1; j < n; ++j) {
                if (shadowQuotesDiffer(quotes_[i], quotes_[j])) {
                    ++differ_[qi][shadowPairIndex(i, j, n)];
                }
            }
        }
    }
}

ShadowMaker::ShadowMaker(std::unique_ptr<Agent> inner, ShadowEvaluator& evaluator)
    : inner_(std::move(inner)), evaluator_(&evaluator) {}

AgentAction ShadowMaker::act(const BookView& view) {
    AgentAction action = inner_->act(view);
    evaluator_->observe(view);
    return action;
}

void ShadowMaker::onFill(const Fill& fill) {
    inner_->onFill(fill);
}

void ShadowMaker::drainParentRecords(std::vector<ParentRecord>& out) {
    inner_->drainParentRecords(out);
}

ShadowSeedResult runShadowSeed(const Config& config, const CompetitiveDealerConfig& dealer,
                               std::size_t focal, StepSink* sink, std::span<const int> floors) {
    ShadowEvaluator evaluator(dealer, static_cast<double>(config.market.opening_price_ticks),
                              floors);
    const SeatFactory factory = [&](const MarketGenerator& market) {
        std::vector<Seat> seats = makeSeats(config, market);
        seats[focal].agent =
            std::make_unique<ShadowMaker>(std::move(seats[focal].agent), evaluator);
        return seats;
    };
    SimulationEngine engine(config, factory, sink);
    ShadowSeedResult result;
    result.status = engine.run(config.run.steps);
    result.seed = config.run.seed;
    result.config_hash = runner::configHash(config);
    result.steps = engine.stepsCompleted();
    result.acts = evaluator.acts();
    result.strategies = evaluator.strategies();
    result.differ = evaluator.differ();
    result.estimators_consistent = evaluator.estimatorsConsistent();
    return result;
}

std::string shadowJsonLine(const ShadowSeedResult& result) {
    using Json = nlohmann::ordered_json;
    Json j = Json::object();
    j["seed"] = result.seed;
    j["config_hash"] = result.config_hash;
    j["steps"] = result.steps;
    j["acts"] = result.acts;
    Json strategies = Json::array();
    for (const ShadowStrategy& s : result.strategies) {
        Json entry = Json::object();
        entry["placement"] = placementName(s.placement);
        entry["s"] = s.s;
        entry["f"] = s.f;
        strategies.push_back(std::move(entry));
    }
    j["strategies"] = std::move(strategies);
    Json q_lots = Json::array();
    for (const std::int64_t q : kShadowQLots) {
        q_lots.push_back(q);
    }
    j["q_lots"] = std::move(q_lots);
    Json differ = Json::array();
    for (const auto& row : result.differ) {
        Json counts = Json::array();
        for (const std::int64_t count : row) {
            counts.push_back(count);
        }
        differ.push_back(std::move(counts));
    }
    j["differ"] = std::move(differ);
    j["estimators_consistent"] = result.estimators_consistent;
    return j.dump() + '\n';
}

std::string parseDealerParams(std::string_view text, CompetitiveDealerConfig& out) {
    nlohmann::json object = nlohmann::json::parse(text.begin(), text.end(), nullptr, false);
    if (object.is_discarded() || !object.is_object()) {
        return "dealer params: not a JSON object";
    }
    if (const auto type = object.find("type"); type != object.end()) {
        if (!type->is_string() || type->get<std::string>() != "competitive_dealer") {
            return "dealer params: \"type\" must be \"competitive_dealer\"";
        }
    } else {
        object["type"] = "competitive_dealer";
    }
    // The calibration values have placeholder defaults (config.hpp), and a zero gamma would
    // make strategies that differ only in s quote alike: they must be given.
    for (const char* key : {"gamma", "beta_ticks", "sigma_prior_ticks", "a_prior_ticks"}) {
        if (!object.contains(key)) {
            return std::string("dealer params: ") + key + " is required";
        }
    }
    nlohmann::json document = nlohmann::json::object();
    document["seats"] = nlohmann::json::array({object});
    const auto parsed = io::parseConfig(document.dump());
    if (!parsed.errors.empty() || !parsed.config.has_value()) {
        std::string message = "dealer params:";
        for (const auto& error : parsed.errors) {
            message += " " + error.field + ": " + error.message + ";";
        }
        return message;
    }
    const auto* dealer = std::get_if<CompetitiveDealerConfig>(&parsed.config->seats.at(0));
    if (dealer == nullptr) {
        return "dealer params: not a competitive_dealer";
    }
    out = *dealer;
    return "";
}

int writeShadowOutput(const std::string& out_path, const std::string& lines, bool overflow,
                      std::ostream& err) {
    if (overflow) {
        err << "dealer_tools shadow: a ledger overflow; nothing is written\n";
        return kExitOverflow;
    }
    std::ofstream file(out_path, std::ios::binary | std::ios::out | std::ios::trunc);
    file << lines;
    file.close();  // a write can fail only here; close() keeps an earlier failure
    if (!file) {
        err << "dealer_tools shadow: cannot write " << out_path << '\n';
        return kExitUsage;
    }
    return 0;
}

int runShadowCommand(std::span<const std::string_view> args, std::ostream& out,
                     std::ostream& err) {
    static_cast<void>(out);
    Options options;
    if (const std::string problem = parseOptions(args, options); !problem.empty()) {
        err << "dealer_tools shadow: " << problem << '\n' << kUsage;
        return kExitUsage;
    }
    // The seed guard: the whole range must lie in one shadow interval of the manifest.
    const auto seeds =
        runner::loadSeedManifest(std::string(runner::defaultSeedManifestPath()));
    if (!seeds.manifest.has_value()) {
        err << "dealer_tools shadow: " << seeds.error << '\n';
        return kExitUsage;
    }
    // (The count wraps to 0 only for the whole 64-bit range, which is refused as empty.)
    if (const std::string problem = runner::checkSeedRange(
            *seeds.manifest, runner::SeedMode::Shadow, options.first_seed,
            options.last_seed - options.first_seed + 1);
        !problem.empty()) {
        err << "dealer_tools shadow: " << problem << '\n';
        return kExitUsage;
    }

    // An existing file is never overwritten: it may be an earlier result, or an input.
    std::error_code ec;
    if (std::filesystem::exists(options.out_path, ec) || ec) {
        err << "dealer_tools shadow: --out " << options.out_path
            << (ec ? " cannot be inspected\n" : " already exists\n");
        return kExitUsage;
    }

    std::string text;
    if (!readText(options.config_path, text)) {
        err << "dealer_tools shadow: cannot read " << options.config_path << '\n';
        return kExitUsage;
    }
    const auto parsed = io::parseConfig(text);
    if (!parsed.errors.empty() || !parsed.config.has_value()) {
        for (const auto& error : parsed.errors) {
            err << "dealer_tools shadow: config error: " << error.field << ": " << error.message
                << '\n';
        }
        return kExitUsage;
    }
    Config config = *parsed.config;
    config.run.steps = options.steps;  // before validate(): the bounded-path rule
    if (const auto errors = validate(config); !errors.empty()) {
        for (const auto& error : errors) {
            err << "dealer_tools shadow: config error: " << error.field << ": " << error.message
                << '\n';
        }
        return kExitUsage;
    }
    for (const SeatConfig& seat : config.seats) {
        if (std::holds_alternative<CompetitiveDealerConfig>(seat)) {
            err << "dealer_tools shadow: the config has a competitive_dealer seat; the shadow "
                   "tool needs a fixed-field config\n";
            return kExitUsage;
        }
    }
    if (options.focal >= config.seats.size() ||
        !std::holds_alternative<FixedSpreadMakerConfig>(config.seats[options.focal])) {
        err << "dealer_tools shadow: seat " << options.focal
            << " is not a fixed_spread_maker of the config\n";
        return kExitUsage;
    }

    std::string dealer_text;
    if (!readText(options.dealer_path, dealer_text)) {
        err << "dealer_tools shadow: cannot read " << options.dealer_path << '\n';
        return kExitUsage;
    }
    CompetitiveDealerConfig dealer;
    if (const std::string problem = parseDealerParams(dealer_text, dealer); !problem.empty()) {
        err << "dealer_tools shadow: " << problem << '\n';
        return kExitUsage;
    }

    // Run every seed first, write after: a failure leaves no partial file.
    std::string lines;
    bool overflow = false;
    for (std::uint64_t seed = options.first_seed;; ++seed) {
        Config seed_config = config;
        seed_config.run.seed = seed;
        const ShadowSeedResult result = runShadowSeed(seed_config, dealer, options.focal,
                                                      nullptr, options.floors);
        overflow = overflow || result.status == EngineStatus::LedgerOverflow;
        lines += shadowJsonLine(result);
        if (seed == options.last_seed) {
            break;
        }
    }
    return writeShadowOutput(options.out_path, lines, overflow, err);
}

}  // namespace equilibrium::dealer_tools
