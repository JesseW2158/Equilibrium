#pragma once
// Private to equilibrium_io: how one JSON object is read into a struct and written back,
// shared by config_json.cpp and learn_json.cpp.

#include <cstddef>
#include <cstdint>
#include <limits>
#include <optional>
#include <string>
#include <string_view>
#include <tuple>
#include <utility>
#include <vector>

#include <nlohmann/json.hpp>

#include "equilibrium/config.hpp"
#include "equilibrium/learn/payoff.hpp"

namespace equilibrium::io::detail {

using Json = nlohmann::json;
using OrderedJson = nlohmann::ordered_json;
using Errors = std::vector<ConfigError>;

inline std::string describe(const Json& v) {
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

inline void typeError(Errors& errors, const std::string& path, const char* expected, const Json& v) {
    errors.push_back({path, "expected " + std::string(expected) + ", got " + describe(v)});
}

// Any JSON number is a valid double, including an integer literal.
inline void readValue(const Json& v, const std::string& path, double& out, Errors& errors) {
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
inline void readValue(const Json& v, const std::string& path, std::int64_t& out, Errors& errors) {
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
inline void readValue(const Json& v, const std::string& path, std::uint64_t& out, Errors& errors) {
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
inline constexpr std::string_view placementName(Placement placement) {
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

inline void readValue(const Json& v, const std::string& path, Placement& out, Errors& errors) {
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
// "pnl_fund" or "edge" (learn.json).
constexpr std::string_view estimatorName(PayoffEstimator estimator) {
    return estimator == PayoffEstimator::Edge ? "edge" : "pnl_fund";
}

inline void readValue(const Json& v, const std::string& path, PayoffEstimator& out, Errors& errors) {
    if (!v.is_string()) {
        typeError(errors, path, "a string (\"pnl_fund\" or \"edge\")", v);
        return;
    }
    const std::string text = v.get<std::string>();
    for (const PayoffEstimator candidate : {PayoffEstimator::PnlFund, PayoffEstimator::Edge}) {
        if (text == estimatorName(candidate)) {
            out = candidate;
            return;
        }
    }
    errors.push_back({path, "unknown estimator \"" + text + "\"; known estimators: pnl_fund, edge"});
}

// An array of non-negative integers (seat indices).
inline void readValue(const Json& v, const std::string& path, std::vector<std::size_t>& out,
                      Errors& errors) {
    if (!v.is_array()) {
        typeError(errors, path, "an array", v);
        return;
    }
    out.clear();
    std::size_t index = 0;
    for (const Json& element : v) {
        std::uint64_t value = 0;
        readValue(element, path + "[" + std::to_string(index++) + "]", value, errors);
        out.push_back(static_cast<std::size_t>(value));
    }
}

template <class T>
const T& jsonValue(const T& value) {
    return value;
}

inline std::string jsonValue(Placement placement) { return std::string(placementName(placement)); }
inline std::string jsonValue(PayoffEstimator estimator) {
    return std::string(estimatorName(estimator));
}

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

// The dotted path of a key of the object at `path` ("" for the document itself).
inline std::string keyPath(const std::string& path, std::string_view name) {
    return path.empty() ? std::string(name) : path + "." + std::string(name);
}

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
                        readValue(*it, keyPath(path, f.name), target.*f.member, errors);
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
            errors.push_back({keyPath(path, key), "unknown key"});
        }
    }
}

template <class S, class... Ts>
void writeFields(OrderedJson& obj, const S& source, const std::tuple<Field<S, Ts>...>& fields) {
    std::apply(
        [&](const auto&... f) { ((obj[std::string(f.name)] = jsonValue(source.*f.member)), ...); },
        fields);
}

// The text as a JSON object; otherwise nothing, with the reason added to `errors`.
inline std::optional<Json> parseObject(std::string_view text, Errors& errors) {
    Json root = Json::parse(text, nullptr, /*allow_exceptions=*/false);
    if (root.is_discarded()) {
        errors.push_back({"", "malformed JSON"});
        return std::nullopt;
    }
    if (!root.is_object()) {
        errors.push_back({"", "expected a JSON object at the top level, got " + describe(root)});
        return std::nullopt;
    }
    return root;
}

// Runs a parser. It never lets a library exception out on its own; this catch is a backstop
// so that none can reach a caller (Emscripten builds have exceptions off).
template <class Result, class Parse>
Result parseGuarded(const Parse& parse) {
    try {
        return parse();
    } catch (const nlohmann::json::exception& e) {
        Result result;
        result.errors.push_back({"", std::string("JSON error: ") + e.what()});
        return result;
    }
}

}  // namespace equilibrium::io::detail
