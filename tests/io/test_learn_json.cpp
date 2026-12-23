#include "equilibrium_io/learn_json.hpp"

#include <catch2/catch_test_macros.hpp>

#include <string>
#include <vector>

#include <nlohmann/json.hpp>

#include "../core/learn_test_config.hpp"

// parseLearnConfig and toJson(LearnConfig) (ADR-011 s8).

namespace io = equilibrium::io;
using equilibrium::LearnConfig;
using equilibrium::PayoffEstimator;
using Json = nlohmann::json;
namespace lt = equilibrium::learn_test;

namespace {

Json valid() {
    return Json{{"learning_seats", {1, 3}},
                {"learning_seed", 18446744073709551615ULL},
                {"estimator", "edge"},
                {"eta", 0},
                {"scale", 2500.5}};
}

// The error paths of parsing `document` against the two-dealer base.
std::vector<std::string> errorFields(const Json& document) {
    const auto parsed = io::parseLearnConfig(document.dump(), lt::base());
    CHECK(parsed.config.has_value() == parsed.errors.empty());
    std::vector<std::string> fields;
    for (const auto& e : parsed.errors) fields.push_back(e.field);
    return fields;
}

}  // namespace

TEST_CASE("parseLearnConfig reads every key, first_episode_seed being optional",
          "[learn][json]") {
    const auto parsed = io::parseLearnConfig(valid().dump(), lt::base());
    REQUIRE(parsed.errors.empty());
    REQUIRE(parsed.config.has_value());
    LearnConfig expected;
    expected.learning_seats = {1, 3};
    expected.learning_seed = 18446744073709551615ULL;
    expected.first_episode_seed = 60'000;
    expected.estimator = PayoffEstimator::Edge;
    expected.eta = 0.0;
    expected.scale = 2500.5;
    CHECK(*parsed.config == expected);
}

TEST_CASE("parseLearnConfig round-trips through toJson in the canonical key order",
          "[learn][json]") {
    LearnConfig config;
    config.learning_seats = {3};
    config.learning_seed = 7;
    config.first_episode_seed = 1950;
    config.estimator = PayoffEstimator::PnlFund;
    config.eta = 0.1;
    config.scale = 1.0 / 3.0;
    const std::string text = io::toJson(config);
    const auto parsed = io::parseLearnConfig(text, lt::base());
    REQUIRE(parsed.config.has_value());
    CHECK(*parsed.config == config);

    std::vector<std::string> keys;
    const auto ordered = nlohmann::ordered_json::parse(text);
    for (const auto& item : ordered.items()) keys.push_back(item.key());
    CHECK(keys == std::vector<std::string>{"learning_seats", "learning_seed", "first_episode_seed",
                                           "estimator", "eta", "scale"});
    CHECK(Json::parse(text).at("estimator") == "pnl_fund");
}

TEST_CASE("parseLearnConfig reports each missing required key", "[learn][json]") {
    for (const char* key : {"learning_seats", "learning_seed", "estimator", "eta", "scale"}) {
        Json document = valid();
        document.erase(key);
        CHECK(errorFields(document) == std::vector<std::string>{key});
    }
}

TEST_CASE("parseLearnConfig rejects unknown keys, wrong types and bad documents",
          "[learn][json]") {
    Json document = valid();
    document["sacle"] = 1;
    CHECK(errorFields(document) == std::vector<std::string>{"sacle"});

    const std::vector<std::pair<std::string, Json>> wrong = {
        {"learning_seats", 1},       {"learning_seed", -1},
        {"learning_seed", 1.0},      {"first_episode_seed", "60000"},
        {"estimator", "pnl"},        {"estimator", 0},
        {"eta", "0"},                {"scale", nullptr}};
    for (const auto& [key, value] : wrong) {
        document = valid();
        document[key] = value;
        CHECK(errorFields(document) == std::vector<std::string>{key});
    }
    document = valid();
    document["learning_seats"] = {1, -3};
    CHECK(errorFields(document) == std::vector<std::string>{"learning_seats[1]"});
    document["learning_seats"] = {"1"};
    CHECK(errorFields(document) == std::vector<std::string>{"learning_seats[0]"});

    CHECK(io::parseLearnConfig("{", lt::base()).errors.size() == 1);
    CHECK(io::parseLearnConfig("[]", lt::base()).errors.size() == 1);
    CHECK_FALSE(io::parseLearnConfig("[]", lt::base()).config.has_value());
}

TEST_CASE("parseLearnConfig applies every validateLearn rule", "[learn][json]") {
    const std::vector<std::pair<std::string, Json>> broken = {
        {"learning_seats", Json::array()}, {"learning_seats", {3, 1}}, {"learning_seats", {1, 9}},
        {"learning_seats", {0}},           {"eta", -0.5},              {"scale", 0}};
    for (const auto& [key, value] : broken) {
        Json document = valid();
        document[key] = value;
        const auto fields = errorFields(document);
        REQUIRE(fields.size() == 1);
        CHECK(fields.front().rfind(key, 0) == 0);
    }
}
