#include "equilibrium_io/learn_json.hpp"

#include <string>
#include <tuple>
#include <utility>

#include "json_detail.hpp"

namespace equilibrium::io {

namespace {

using namespace detail;

constexpr auto kLearnFields = std::make_tuple(
    field("learning_seats", &LearnConfig::learning_seats),
    field("learning_seed", &LearnConfig::learning_seed),
    field("first_episode_seed", &LearnConfig::first_episode_seed),
    field("estimator", &LearnConfig::estimator), field("eta", &LearnConfig::eta),
    field("scale", &LearnConfig::scale));
static_assert(tableCoversStruct<LearnConfig>(kLearnFields),
              "LearnConfig has a member that is not in kLearnFields (or the table repeats a key)");

LearnParseResult parseImpl(std::string_view json_text, const Config& base) {
    LearnParseResult result;
    Errors& errors = result.errors;
    const std::optional<Json> document = parseObject(json_text, errors);
    if (!document) {
        return result;
    }
    for (const char* key : {"learning_seats", "learning_seed", "estimator", "eta", "scale"}) {
        if (!document->contains(key)) {
            errors.push_back({key, "missing required key"});
        }
    }
    LearnConfig config;
    readFields(*document, "", config, kLearnFields, errors);
    if (errors.empty()) {
        errors = validateLearn(base, config);
    }
    if (errors.empty()) {
        result.config = std::move(config);
    }
    return result;
}

}  // namespace

LearnParseResult parseLearnConfig(std::string_view json_text, const Config& base) {
    return parseGuarded<LearnParseResult>([&] { return parseImpl(json_text, base); });
}

std::string toJson(const LearnConfig& config) {
    OrderedJson j = OrderedJson::object();
    writeFields(j, config, kLearnFields);
    return j.dump(2);
}

}  // namespace equilibrium::io
