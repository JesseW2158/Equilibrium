#include "equilibrium_io/config_json.hpp"

#include <cstddef>
#include <cstdint>
#include <limits>
#include <string>
#include <string_view>
#include <tuple>
#include <utility>
#include <variant>
#include <vector>

#include <nlohmann/json.hpp>

namespace equilibrium::io {

namespace {

using Json = nlohmann::json;
using OrderedJson = nlohmann::ordered_json;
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

// A placement is one of the strings "improve", "join", "behind" (ADR-010 s2); anything
// else, including a number, is an error at the key's path.
constexpr std::string_view placementName(Placement placement) {
    switch (placement) {
        case Placement::Improve:
            return "improve";
        case Placement::Join:
            return "join";
        case Placement::Behind:
            return "behind";
    }
    return "";
}

void readValue(const Json& v, const std::string& path, Placement& out, Errors& errors) {
    if (!v.is_string()) {
        typeError(errors, path, "a string (\"improve\", \"join\" or \"behind\")", v);
        return;
    }
    const std::string text = v.get<std::string>();
    for (const Placement candidate : {Placement::Improve, Placement::Join, Placement::Behind}) {
        if (text == placementName(candidate)) {
            out = candidate;
            return;
        }
    }
    errors.push_back({path, "unknown placement \"" + text +
                                "\"; known placements: improve, join, behind"});
}

// What a member becomes in the output document: itself, except a placement, which is its
// name.
template <class T>
const T& jsonValue(const T& value) {
    return value;
}

std::string jsonValue(Placement placement) { return std::string(placementName(placement)); }

// ---------------------------------------------------------------------------
// Section tables. Each section struct is described by ONE table of (JSON key,
// pointer to member), in declaration order; parsing and toJson both walk it, so a
// key cannot be read and not written, or the reverse. A static_assert per table
// fails to compile when the struct has a data member the table does not list.
// To add a member: add it to the struct (config.hpp) and one line to its table.
// ---------------------------------------------------------------------------

template <class S, class T>
struct Field {
    std::string_view name;
    T S::* member;
};

template <class S, class T>
constexpr Field<S, T> field(std::string_view name, T S::* member) {
    return {name, member};
}

// A type convertible to anything, to probe how many initializers an aggregate takes.
struct AnyValue {
    template <class T>
    operator T() const;  // declared only: used in unevaluated contexts
};

template <class S, std::size_t... I>
constexpr bool initializableWith(std::index_sequence<I...>) {
    return requires { S{(static_cast<void>(I), AnyValue{})...}; };
}

// Number of data members of the aggregate S: the largest N for which S{x1..xN}
// is well-formed. Valid for aggregates whose members are scalars (all of ours); a
// nested aggregate member would make it over-count, so the tables' static_asserts
// would fire and the counter would have to be revisited.
template <class S, std::size_t N = 0>
constexpr std::size_t memberCount() {
    if constexpr (initializableWith<S>(std::make_index_sequence<N + 1>{})) {
        return memberCount<S, N + 1>();
    } else {
        return N;
    }
}

template <class S, class... Ts>
constexpr bool namesDistinct(const std::tuple<Field<S, Ts>...>& fields) {
    return std::apply(
        [](const auto&... f) {
            const std::string_view names[] = {f.name...};
            for (std::size_t i = 0; i < sizeof...(Ts); ++i) {
                for (std::size_t j = i + 1; j < sizeof...(Ts); ++j) {
                    if (names[i] == names[j]) {
                        return false;
                    }
                }
            }
            return true;
        },
        fields);
}

// True if the table lists as many entries as S has members and no key name
// repeats (a repeated entry would otherwise stand in for a missing member).
template <class S, class... Ts>
constexpr bool tableCoversStruct(const std::tuple<Field<S, Ts>...>& fields) {
    return sizeof...(Ts) == memberCount<S>() && namesDistinct(fields);
}

constexpr auto kRunFields =
    std::make_tuple(field("seed", &RunConfig::seed), field("steps", &RunConfig::steps));
static_assert(tableCoversStruct<RunConfig>(kRunFields),
              "RunConfig has a member that is not in kRunFields (or the table repeats a key)");

constexpr auto kMarketFields =
    std::make_tuple(field("opening_price_ticks", &MarketConfig::opening_price_ticks),
                    field("drift_per_step", &MarketConfig::drift_per_step),
                    field("sigma_quiet", &MarketConfig::sigma_quiet),
                    field("sigma_stressed", &MarketConfig::sigma_stressed),
                    field("p_quiet_to_stressed", &MarketConfig::p_quiet_to_stressed),
                    field("p_stressed_to_quiet", &MarketConfig::p_stressed_to_quiet));
static_assert(tableCoversStruct<MarketConfig>(kMarketFields),
              "MarketConfig has a member that is not in kMarketFields (or the table repeats a "
              "key)");

constexpr auto kNoiseFields =
    std::make_tuple(field("arrival_rate", &NoiseConfig::arrival_rate),
                    field("p_market", &NoiseConfig::p_market),
                    field("offset_mean_ticks", &NoiseConfig::offset_mean_ticks),
                    field("size_log_mu", &NoiseConfig::size_log_mu),
                    field("size_log_sigma", &NoiseConfig::size_log_sigma),
                    field("max_order_qty", &NoiseConfig::max_order_qty),
                    field("lifetime_mean_steps", &NoiseConfig::lifetime_mean_steps));
static_assert(tableCoversStruct<NoiseConfig>(kNoiseFields),
              "NoiseConfig has a member that is not in kNoiseFields (or the table repeats a key)");

constexpr auto kFixedSpreadMakerFields =
    std::make_tuple(field("half_spread_ticks", &FixedSpreadMakerConfig::half_spread_ticks),
                    field("quote_qty", &FixedSpreadMakerConfig::quote_qty));
static_assert(tableCoversStruct<FixedSpreadMakerConfig>(kFixedSpreadMakerFields),
              "FixedSpreadMakerConfig has a member that is not in kFixedSpreadMakerFields (or the "
              "table repeats a key)");

constexpr auto kInformedTraderFields =
    std::make_tuple(field("entry_threshold_ticks", &InformedTraderConfig::entry_threshold_ticks),
                    field("exit_threshold_ticks", &InformedTraderConfig::exit_threshold_ticks),
                    field("inventory_cap", &InformedTraderConfig::inventory_cap),
                    field("order_qty", &InformedTraderConfig::order_qty),
                    field("lag_steps", &InformedTraderConfig::lag_steps),
                    field("max_participation", &InformedTraderConfig::max_participation));
static_assert(tableCoversStruct<InformedTraderConfig>(kInformedTraderFields),
              "InformedTraderConfig has a member that is not in kInformedTraderFields (or the "
              "table repeats a key)");

constexpr auto kInstitutionalTraderFields =
    std::make_tuple(field("parent_qty", &InstitutionalTraderConfig::parent_qty),
                    field("duration_steps", &InstitutionalTraderConfig::duration_steps),
                    field("slices", &InstitutionalTraderConfig::slices),
                    field("gap_steps", &InstitutionalTraderConfig::gap_steps),
                    field("limit_offset_ticks", &InstitutionalTraderConfig::limit_offset_ticks));
static_assert(tableCoversStruct<InstitutionalTraderConfig>(kInstitutionalTraderFields),
              "InstitutionalTraderConfig has a member that is not in "
              "kInstitutionalTraderFields (or the table repeats a key)");

constexpr auto kCompetitiveDealerFields = std::make_tuple(
    field("quote_qty", &CompetitiveDealerConfig::quote_qty),
    field("placement", &CompetitiveDealerConfig::placement),
    field("skew_multiplier", &CompetitiveDealerConfig::skew_multiplier),
    field("floor_multiplier", &CompetitiveDealerConfig::floor_multiplier),
    field("gamma", &CompetitiveDealerConfig::gamma),
    field("beta_ticks", &CompetitiveDealerConfig::beta_ticks),
    field("horizon_steps", &CompetitiveDealerConfig::horizon_steps),
    field("ofi_window_steps", &CompetitiveDealerConfig::ofi_window_steps),
    field("sigma_prior_ticks", &CompetitiveDealerConfig::sigma_prior_ticks),
    field("sigma_half_life_steps", &CompetitiveDealerConfig::sigma_half_life_steps),
    field("a_prior_ticks", &CompetitiveDealerConfig::a_prior_ticks),
    field("a_volume_memory_shares", &CompetitiveDealerConfig::a_volume_memory_shares),
    field("default_markup_ticks", &CompetitiveDealerConfig::default_markup_ticks),
    field("inventory_limit_shares", &CompetitiveDealerConfig::inventory_limit_shares));
static_assert(tableCoversStruct<CompetitiveDealerConfig>(kCompetitiveDealerFields),
              "CompetitiveDealerConfig has a member that is not in kCompetitiveDealerFields (or "
              "the table repeats a key)");

// One seat type: the JSON "type" name, the SeatConfig alternative and its table.
template <class S, class Fields>
struct SeatKind {
    using Struct = S;
    std::string_view type;
    Fields fields;
};

template <class S, class Fields>
constexpr SeatKind<S, Fields> seatKind(std::string_view type, const Fields& fields) {
    return {type, fields};
}

constexpr auto kSeatKinds = std::make_tuple(
    seatKind<FixedSpreadMakerConfig>("fixed_spread_maker", kFixedSpreadMakerFields),
    seatKind<InformedTraderConfig>("informed_trader", kInformedTraderFields),
    seatKind<InstitutionalTraderConfig>("institutional_trader", kInstitutionalTraderFields),
    seatKind<CompetitiveDealerConfig>("competitive_dealer", kCompetitiveDealerFields));
static_assert(std::tuple_size_v<decltype(kSeatKinds)> == std::variant_size_v<SeatConfig>,
              "every SeatConfig alternative needs one entry in kSeatKinds (and the reverse)");

// ---------------------------------------------------------------------------
// Parsing
// ---------------------------------------------------------------------------

// Reads the members listed in `fields` from the object `obj` into `target`, in
// table order, then reports every key of `obj` that the table does not list.
// `path` is the dotted path of `obj` ("noise", "seats[1]"); the key `ignored`
// (a seat's "type") is neither read nor reported.
template <class S, class... Ts>
void readFields(const Json& obj, const std::string& path, S& target,
                const std::tuple<Field<S, Ts>...>& fields, Errors& errors,
                std::string_view ignored = {}) {
    std::apply(
        [&](const auto&... f) {
            (
                [&] {
                    const auto it = obj.find(std::string(f.name));
                    if (it != obj.end()) {
                        readValue(*it, path + "." + std::string(f.name), target.*f.member, errors);
                    }
                }(),
                ...);
        },
        fields);
    for (const auto& item : obj.items()) {
        const std::string& key = item.key();
        bool known = !ignored.empty() && key == ignored;
        std::apply([&](const auto&... f) { known = known || ((f.name == key) || ...); }, fields);
        if (!known) {
            errors.push_back({path + "." + key, "unknown key"});
        }
    }
}

template <class S, class... Ts>
void readSection(const Json& root, std::string_view name, S& target,
                 const std::tuple<Field<S, Ts>...>& fields, Errors& errors) {
    const auto it = root.find(std::string(name));
    if (it == root.end()) {
        return;
    }
    if (!it->is_object()) {
        typeError(errors, std::string(name), "an object", *it);
        return;
    }
    readFields(*it, std::string(name), target, fields, errors);
}

// If `kind` is the seat type named `type`, reads the seat into config.seats.
template <class Kind>
bool readSeatAs(const Kind& kind, const std::string& type, const Json& element,
                const std::string& path, Config& config, Errors& errors) {
    if (kind.type != type) {
        return false;
    }
    typename Kind::Struct seat;
    readFields(element, path, seat, kind.fields, errors, "type");
    config.seats.emplace_back(seat);
    return true;
}

std::string knownSeatTypes() {
    std::string names;
    std::apply(
        [&](const auto&... kind) {
            (
                [&] {
                    names += names.empty() ? "" : ", ";
                    names += std::string(kind.type);
                }(),
                ...);
        },
        kSeatKinds);
    return names;
}

void readSeat(const Json& element, std::size_t index, Config& config, Errors& errors) {
    const std::string path = "seats[" + std::to_string(index) + "]";
    if (!element.is_object()) {
        typeError(errors, path, "an object", element);
        return;
    }
    const std::string type_path = path + ".type";
    const auto type_it = element.find("type");
    if (type_it == element.end()) {
        errors.push_back(
            {type_path, "missing required key; known seat types: " + knownSeatTypes()});
        return;
    }
    if (!type_it->is_string()) {
        typeError(errors, type_path, "a string", *type_it);
        return;
    }
    const std::string type = type_it->get<std::string>();
    const bool matched = std::apply(
        [&](const auto&... kind) {
            return (readSeatAs(kind, type, element, path, config, errors) || ...);
        },
        kSeatKinds);
    if (!matched) {
        errors.push_back({type_path, "unknown seat type \"" + type +
                                         "\"; known seat types: " + knownSeatTypes()});
    }
}

void readSeats(const Json& root, Config& config, Errors& errors) {
    const auto it = root.find("seats");
    if (it == root.end()) {
        return;
    }
    if (!it->is_array()) {
        typeError(errors, "seats", "an array", *it);
        return;
    }
    std::size_t index = 0;
    for (const Json& element : *it) {
        readSeat(element, index++, config, errors);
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
    readSection(root, "run", config.run, kRunFields, errors);
    readSection(root, "market", config.market, kMarketFields, errors);
    readSection(root, "noise", config.noise, kNoiseFields, errors);
    readSeats(root, config, errors);

    for (const auto& item : root.items()) {
        const std::string& name = item.key();
        if (name != "run" && name != "market" && name != "noise" && name != "seats") {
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

// ---------------------------------------------------------------------------
// Writing
// ---------------------------------------------------------------------------

template <class S, class... Ts>
void writeFields(OrderedJson& obj, const S& source, const std::tuple<Field<S, Ts>...>& fields) {
    std::apply(
        [&](const auto&... f) { ((obj[std::string(f.name)] = jsonValue(source.*f.member)), ...); },
        fields);
}

template <class S, class... Ts>
OrderedJson sectionToJson(const S& source, const std::tuple<Field<S, Ts>...>& fields) {
    OrderedJson obj = OrderedJson::object();
    writeFields(obj, source, fields);
    return obj;
}

// If `seat` holds this kind's alternative, appends it to `array`.
template <class Kind>
void writeSeatAs(const Kind& kind, const SeatConfig& seat, OrderedJson& array) {
    if (const auto* held = std::get_if<typename Kind::Struct>(&seat)) {
        OrderedJson obj = OrderedJson::object();
        obj["type"] = std::string(kind.type);
        writeFields(obj, *held, kind.fields);
        array.push_back(std::move(obj));
    }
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
    OrderedJson j;
    j["run"] = sectionToJson(config.run, kRunFields);
    j["market"] = sectionToJson(config.market, kMarketFields);
    j["noise"] = sectionToJson(config.noise, kNoiseFields);

    OrderedJson seats = OrderedJson::array();
    for (const SeatConfig& seat : config.seats) {
        std::apply([&](const auto&... kind) { (writeSeatAs(kind, seat, seats), ...); },
                   kSeatKinds);
    }
    j["seats"] = std::move(seats);

    return j.dump(2);
}

}  // namespace equilibrium::io
