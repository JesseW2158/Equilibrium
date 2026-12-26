#include "equilibrium_web/demo_data.hpp"

#include <algorithm>
#include <cmath>
#include <utility>
#include <variant>

#include "equilibrium/learn/frozen.hpp"
#include "equilibrium/learn/strategy_grid.hpp"
#include "equilibrium_io/config_json.hpp"
#include "json_util.hpp"

namespace equilibrium::web {

namespace {

using detail::Errors;
using detail::Json;

constexpr std::string_view kMarketKeys[] = {
    "id",     "field",          "informed", "volatilities", "caveats", "off_base_volatility_caveats",
    "sources", "config",        "learning_seats",           "mixes"};

std::string element(const std::string& path, std::size_t i) {
    return path + "[" + std::to_string(i) + "]";
}

Config scaled(Config config, double volatility) {
    config.market.sigma_quiet *= volatility;
    config.market.sigma_stressed *= volatility;
    return config;
}

void readConfig(const Json& value, const std::string& path, Config& out, Errors& errors) {
    const io::ConfigParseResult parsed =
        io::parseConfig(value.dump(-1, ' ', false, Json::error_handler_t::replace));
    for (const ConfigError& error : parsed.errors) {
        errors.push_back({error.field.empty() ? path : path + "." + error.field, error.message});
    }
    if (parsed.config) {
        out = *parsed.config;
    }
}

void readVolatilities(const Json& value, const std::string& path, std::vector<double>& out,
                      Errors& errors) {
    if (!value.is_array() || value.empty()) {
        errors.push_back({path, "expected a non-empty array"});
        return;
    }
    for (const Json& item : value) {
        const double v = item.is_number() ? item.get<double>() : 0.0;
        if (v != 0.5 && v != 1.0 && v != 2.0) {
            errors.push_back({path, "each volatility is 0.5, 1 or 2"});
            return;
        }
        if (std::find(out.begin(), out.end(), v) != out.end()) {
            errors.push_back({path, "repeated volatility"});
            return;
        }
        out.push_back(v);
    }
    if (std::find(out.begin(), out.end(), 1.0) == out.end()) {
        errors.push_back({path, "must contain 1"});
    }
}

// Precondition: config is the market's parsed config.
void readLearningSeats(const Json& value, const std::string& path, const Config& config,
                       std::vector<std::size_t>& out, Errors& errors) {
    if (!value.is_array() || value.empty()) {
        errors.push_back({path, "expected a non-empty array"});
        return;
    }
    std::size_t i = 0;
    for (const Json& item : value) {
        const std::string at = element(path, i++);
        if (!item.is_number_unsigned() || item.get<std::uint64_t>() >= config.seats.size()) {
            errors.push_back({at, "expected a seat index"});
            return;
        }
        const auto seat = static_cast<std::size_t>(item.get<std::uint64_t>());
        if (!out.empty() && seat <= out.back()) {
            errors.push_back({at, "seats must be strictly increasing"});
            return;
        }
        if (!std::holds_alternative<CompetitiveDealerConfig>(config.seats[seat])) {
            errors.push_back({at, "a learning seat must be a competitive_dealer"});
            return;
        }
        out.push_back(seat);
    }
}

// The preconditions of Rng::categorical, and a finite sum.
void readMixes(const Json& value, const std::string& path, std::size_t seats,
               std::vector<std::vector<double>>& out, Errors& errors) {
    if (!value.is_array() || value.size() != seats) {
        errors.push_back({path, "expected one mix per learning seat"});
        return;
    }
    std::size_t i = 0;
    for (const Json& row : value) {
        const std::string at = element(path, i++);
        if (!row.is_array() || row.size() != kNumStrategies) {
            errors.push_back({at, "expected " + std::to_string(kNumStrategies) + " weights"});
            continue;
        }
        std::vector<double> mix;
        double sum = 0.0;
        bool valid = true;
        for (const Json& item : row) {
            const double w = item.is_number() ? item.get<double>() : -1.0;
            valid = valid && std::isfinite(w) && w >= 0.0;
            sum += w;
            mix.push_back(w);
        }
        if (!valid || !std::isfinite(sum) || !(sum > 0.0)) {
            errors.push_back({at, "weights must be finite, >= 0 and have a positive sum"});
            continue;
        }
        out.push_back(std::move(mix));
    }
}

void readMarket(const Json& value, const std::string& path, DemoMarket& market, Errors& errors) {
    if (!value.is_object()) {
        errors.push_back({path, "expected an object"});
        return;
    }
    if (!detail::checkKeys(value, path + ".", kMarketKeys, errors)) {
        return;
    }
    const Json& id = *value.find("id");
    if (id.is_string() && !id.get_ref<const std::string&>().empty()) {
        market.id = id.get_ref<const std::string&>();
    } else {
        errors.push_back({path + ".id", "expected a non-empty string"});
    }

    const std::size_t before_config = errors.size();
    readConfig(*value.find("config"), path + ".config", market.config, errors);
    const bool have_config = errors.size() == before_config;

    const std::size_t before_volatilities = errors.size();
    readVolatilities(*value.find("volatilities"), path + ".volatilities", market.volatilities,
                     errors);
    if (!have_config) {
        return;
    }
    if (errors.size() == before_volatilities) {
        for (const double volatility : market.volatilities) {
            if (!validate(scaled(market.config, volatility)).empty()) {
                errors.push_back({path + ".volatilities", "gives an invalid config"});
                break;
            }
        }
    }

    const std::size_t before_seats = errors.size();
    readLearningSeats(*value.find("learning_seats"), path + ".learning_seats", market.config,
                      market.learning_seats, errors);
    if (errors.size() == before_seats) {
        readMixes(*value.find("mixes"), path + ".mixes", market.learning_seats.size(),
                  market.mixes, errors);
    }
}

}  // namespace

DemoDataResult parseDemoData(std::string_view json_text) {
    DemoDataResult result;
    Json root;
    constexpr std::string_view kKeys[] = {"markets"};
    if (!detail::parseObject(json_text, root, result.errors) ||
        !detail::checkKeys(root, "", kKeys, result.errors)) {
        return result;
    }
    const Json& list = *root.find("markets");
    if (!list.is_array() || list.empty()) {
        result.errors.push_back({"markets", "expected a non-empty array"});
        return result;
    }
    std::vector<DemoMarket> markets;
    for (const Json& value : list) {
        const std::string path = element("markets", markets.size());
        DemoMarket market;
        readMarket(value, path, market, result.errors);
        for (const DemoMarket& other : markets) {
            if (!market.id.empty() && other.id == market.id) {
                result.errors.push_back({path + ".id", "repeated id"});
            }
        }
        markets.push_back(std::move(market));
    }
    if (result.errors.empty()) {
        result.markets = std::move(markets);
    }
    return result;
}

ResolvedRun resolveRun(const std::vector<DemoMarket>& markets, const RunRequest& request) {
    ResolvedRun result;
    const auto market =
        std::find_if(markets.begin(), markets.end(),
                     [&request](const DemoMarket& m) { return m.id == request.market; });
    if (market == markets.end()) {
        result.errors.push_back({"market", "unknown market"});
    } else if (std::find(market->volatilities.begin(), market->volatilities.end(),
                         request.volatility) == market->volatilities.end()) {
        result.errors.push_back({"volatility", "not offered by this market"});
    }
    if (request.seed < kFirstDemoSeed || request.seed > kLastDemoSeed) {
        result.errors.push_back({"seed", "outside the demo range " +
                                             std::to_string(kFirstDemoSeed) + " to " +
                                             std::to_string(kLastDemoSeed)});
    }
    if (!result.errors.empty()) {
        return result;
    }
    const std::vector<std::size_t> profile =
        drawProfile(market->learning_seats, market->mixes, request.seed);
    Config config = scaled(
        profileConfigs(market->config, market->learning_seats, profile, request.seed).front(),
        request.volatility);
    result.errors = validate(config);
    if (result.errors.empty()) {
        result.config = std::move(config);
    }
    return result;
}

}  // namespace equilibrium::web
