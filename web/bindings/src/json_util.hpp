#pragma once
// Private to equilibrium_web. Nothing here may throw (demo_data.hpp).

#include <string>
#include <string_view>
#include <utility>
#include <vector>

#include <nlohmann/json.hpp>

#include "equilibrium/config.hpp"

namespace equilibrium::web::detail {

using Json = nlohmann::json;
using Errors = std::vector<ConfigError>;

// The document if it is a JSON object, else one error for the whole document. Invalid UTF-8
// is a parse error.
inline bool parseObject(std::string_view text, Json& out, Errors& errors) {
    out = Json::parse(text, nullptr, /*allow_exceptions=*/false);
    if (out.is_discarded()) {
        errors.push_back({"", "malformed JSON"});
        return false;
    }
    if (!out.is_object()) {
        errors.push_back({"", "expected a JSON object"});
        return false;
    }
    return true;
}

// Exactly these keys: one error for each missing one, then one for each unknown one.
// Precondition: object.is_object(). `prefix` is prepended to the key in the field.
template <std::size_t N>
bool checkKeys(const Json& object, const std::string& prefix, const std::string_view (&keys)[N],
               Errors& errors) {
    const std::size_t before = errors.size();
    for (const std::string_view key : keys) {
        if (object.find(key) == object.end()) {
            errors.push_back({prefix + std::string(key), "missing key"});
        }
    }
    for (const auto& item : object.items()) {
        bool known = false;
        for (const std::string_view key : keys) {
            known = known || item.key() == key;
        }
        if (!known) {
            errors.push_back({prefix + item.key(), "unknown key"});
        }
    }
    return errors.size() == before;
}

}  // namespace equilibrium::web::detail
