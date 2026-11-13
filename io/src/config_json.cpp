#include "equilibrium_io/config_json.hpp"

#include <algorithm>
#include <cstdint>
#include <functional>
#include <limits>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

#include <nlohmann/json.hpp>

namespace equilibrium::io {

namespace {

using Json = nlohmann::json;
using Errors = std::vector<ConfigError>;

std::string describe(const Json& v) {
    if (v.is_number_unsigned()) {
        return "an integer";
    }
    if (v.is_number_integer()) {
        return "a negative integer";
    }
    if (v.is_number_float()) {
        return "a floating-point number";
    }
    if (v.is_string()) {
        return "a string";
    }
    if (v.is_boolean()) {
        return "a boolean";
    }
    if (v.is_null()) {
        return "null";
    }
    if (v.is_array()) {
        return "an array";
    }
    if (v.is_object()) {
        return "an object";
    }
    return "an unsupported value";
}

void typeError(Errors& errors, const std::string& path, const char* expected, const Json& v) {
    errors.push_back({path, "expected " + std::string(expected) + ", got " + describe(v)});
}

// Any JSON number is a valid double, including an integer literal.
void readValue(const Json& v, const std::string& path, double& out, Errors& errors) {
    if (v.is_number_float()) {
        out = v.get<double>();
    } else if (v.is_number_unsigned()) {
        out = static_cast<double>(v.get<std::uint64_t>());
    } else if (v.is_number_integer()) {
        out = static_cast<double>(v.get<std::int64_t>());
    } else {
        typeError(errors, path, "a number", v);
    }
}

// Signed integer: any integer literal that fits int64. Range is validate()'s job.
void readValue(const Json& v, const std::string& path, std::int64_t& out, Errors& errors) {
    if (v.is_number_unsigned()) {
        const std::uint64_t u = v.get<std::uint64_t>();
        if (u > static_cast<std::uint64_t>(std::numeric_limits<std::int64_t>::max())) {
            errors.push_back({path, "integer does not fit in a signed 64-bit integer"});
        } else {
            out = static_cast<std::int64_t>(u);
        }
    } else if (v.is_number_integer()) {
        out = v.get<std::int64_t>();
    } else {
        typeError(errors, path, "an integer", v);
    }
}

// Unsigned 64-bit integer: a negative number or a floating-point literal is a type error.
void readValue(const Json& v, const std::string& path, std::uint64_t& out, Errors& errors) {
    if (v.is_number_unsigned()) {
        out = v.get<std::uint64_t>();
    } else if (v.is_number_integer()) {
        errors.push_back({path, "expected a non-negative integer, got a negative integer"});
    } else {
        typeError(errors, path, "a non-negative integer", v);
    }
}

// One key of a section struct S, read through a pointer to member.
template <class S>
struct Key {
    std::string_view name;
    std::function<void(const Json&, const std::string&, S&, Errors&)> read;
};

template <class S, class T>
Key<S> key(std::string_view name, T S::* member) {
    return {name, [member](const Json& v, const std::string& path, S& section, Errors& errors) {
                readValue(v, path, section.*member, errors);
            }};
}

template <class S>
void readSection(const Json& root, std::string_view name, S& target,
                 const std::vector<Key<S>>& keys, Errors& errors) {
    const auto section_it = root.find(std::string(name));
    if (section_it == root.end()) {
        return;
    }
    const Json& section = *section_it;
    if (!section.is_object()) {
        errors.push_back({std::string(name), "expected an object, got " + describe(section)});
        return;
    }
    // Known keys in declaration order, then unknown keys.
    for (const auto& k : keys) {
        const auto it = section.find(std::string(k.name));
        if (it != section.end()) {
            k.read(*it, std::string(name) + "." + std::string(k.name), target, errors);
        }
    }
    for (const auto& item : section.items()) {
        const bool known = std::any_of(keys.begin(), keys.end(), [&](const Key<S>& k) {
            return k.name == item.key();
        });
        if (!known) {
            errors.push_back({std::string(name) + "." + item.key(), "unknown key"});
        }
    }
}

ConfigParseResult parseImpl(std::string_view json_text) {
    ConfigParseResult result;
    Errors& errors = result.errors;

    const Json root = Json::parse(json_text, nullptr, /*allow_exceptions=*/false);
    if (root.is_discarded()) {
        errors.push_back({"", "malformed JSON"});
        return result;
    }
    if (!root.is_object()) {
        errors.push_back({"", "expected a JSON object at the top level, got " + describe(root)});
        return result;
    }

    Config config;
    readSection<RunConfig>(root, "run", config.run,
                           {key("seed", &RunConfig::seed), key("steps", &RunConfig::steps)},
                           errors);
    readSection<MarketConfig>(
        root, "market", config.market,
        {key("opening_price_ticks", &MarketConfig::opening_price_ticks),
         key("drift_per_step", &MarketConfig::drift_per_step),
         key("sigma_quiet", &MarketConfig::sigma_quiet),
         key("sigma_stressed", &MarketConfig::sigma_stressed),
         key("p_quiet_to_stressed", &MarketConfig::p_quiet_to_stressed),
         key("p_stressed_to_quiet", &MarketConfig::p_stressed_to_quiet)},
        errors);
    readSection<NoiseConfig>(root, "noise", config.noise,
                             {key("arrival_rate", &NoiseConfig::arrival_rate),
                              key("p_market", &NoiseConfig::p_market),
                              key("offset_mean_ticks", &NoiseConfig::offset_mean_ticks),
                              key("size_log_mu", &NoiseConfig::size_log_mu),
                              key("size_log_sigma", &NoiseConfig::size_log_sigma),
                              key("max_order_qty", &NoiseConfig::max_order_qty),
                              key("lifetime_mean_steps", &NoiseConfig::lifetime_mean_steps)},
                             errors);

    for (const auto& item : root.items()) {
        const std::string& name = item.key();
        if (name != "run" && name != "market" && name != "noise") {
            errors.push_back({name, "unknown section"});
        }
    }

    if (errors.empty()) {
        errors = validate(config);
    }
    if (errors.empty()) {
        result.config = config;
    }
    return result;
}

}  // namespace

ConfigParseResult parseConfig(std::string_view json_text) {
    // parseImpl never lets a library exception out on its own; this catch is a
    // backstop so that none can reach a caller (Emscripten builds have exceptions off).
    try {
        return parseImpl(json_text);
    } catch (const nlohmann::json::exception& e) {
        ConfigParseResult result;
        result.errors.push_back({"", std::string("JSON error: ") + e.what()});
        return result;
    }
}

std::string toJson(const Config& config) {
    nlohmann::ordered_json j;
    j["run"] = nlohmann::ordered_json::object();
    j["run"]["seed"] = config.run.seed;
    j["run"]["steps"] = config.run.steps;

    j["market"] = nlohmann::ordered_json::object();
    j["market"]["opening_price_ticks"] = config.market.opening_price_ticks;
    j["market"]["drift_per_step"] = config.market.drift_per_step;
    j["market"]["sigma_quiet"] = config.market.sigma_quiet;
    j["market"]["sigma_stressed"] = config.market.sigma_stressed;
    j["market"]["p_quiet_to_stressed"] = config.market.p_quiet_to_stressed;
    j["market"]["p_stressed_to_quiet"] = config.market.p_stressed_to_quiet;

    j["noise"] = nlohmann::ordered_json::object();
    j["noise"]["arrival_rate"] = config.noise.arrival_rate;
    j["noise"]["p_market"] = config.noise.p_market;
    j["noise"]["offset_mean_ticks"] = config.noise.offset_mean_ticks;
    j["noise"]["size_log_mu"] = config.noise.size_log_mu;
    j["noise"]["size_log_sigma"] = config.noise.size_log_sigma;
    j["noise"]["max_order_qty"] = config.noise.max_order_qty;
    j["noise"]["lifetime_mean_steps"] = config.noise.lifetime_mean_steps;

    return j.dump(2);
}

}  // namespace equilibrium::io
