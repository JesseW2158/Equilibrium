// The frozen data file and the config a request runs (ADR-013).
#include <catch2/catch_test_macros.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <string>
#include <variant>
#include <vector>

#include <nlohmann/json.hpp>

#include "equilibrium/config.hpp"
#include "equilibrium/learn/frozen.hpp"
#include "equilibrium_io/config_json.hpp"
#include "equilibrium_web/demo_data.hpp"
#include "output.hpp"
#include "web_test_support.hpp"

using equilibrium::Config;
using equilibrium::web::DemoMarket;
using equilibrium::web::parseDemoData;
using equilibrium::web::resolveRun;
using equilibrium::web::RunRequest;
using Json = nlohmann::json;

namespace {

std::vector<DemoMarket> demoMarkets() {
    auto parsed = parseDemoData(web_test::dataText());
    REQUIRE(parsed.errors.empty());
    return parsed.markets;
}

Config repoConfig(const std::string& relative) {
    const auto parsed = equilibrium::io::parseConfig(web_test::repoFile(relative));
    REQUIRE(parsed.config);
    return *parsed.config;
}

}  // namespace

TEST_CASE("web data: every market equals its committed sources", "[web]") {
    const std::vector<DemoMarket> markets = demoMarkets();
    const Json file = Json::parse(web_test::dataText());
    REQUIRE(markets.size() == 4);
    REQUIRE(file.at("markets").size() == 4);
    for (std::size_t i = 0; i < markets.size(); ++i) {
        const Json& entry = file.at("markets").at(i);
        const DemoMarket& market = markets[i];
        INFO(market.id);
        CHECK(market.id == entry.at("id").get<std::string>());
        CHECK(market.config ==
              repoConfig(entry.at("sources").at("config").get<std::string>()));
        const Json mixes = Json::parse(
            web_test::repoFile(entry.at("sources").at("mixes").get<std::string>()));
        CHECK(market.mixes ==
              mixes.at("average_mixes").get<std::vector<std::vector<double>>>());
        CHECK(market.learning_seats ==
              mixes.at("learning_seats").get<std::vector<std::size_t>>());
        CHECK(market.volatilities == entry.at("volatilities").get<std::vector<double>>());
        CHECK(equilibrium::runner::configHash(market.config) ==
              entry.at("sources").at("config_hash").get<std::string>());
    }
}

// Config only, no simulation: a draw that always took the most-played strategy, or took another
// seed, would pass the golden test, because the learned mixes are close to pure.
TEST_CASE("web data: the strategies are drawn as the evaluation draws them", "[web]") {
    const std::vector<DemoMarket> markets = demoMarkets();
    const Json file = Json::parse(web_test::dataText());
    for (std::size_t i = 0; i < markets.size(); ++i) {
        const Json sources = file.at("markets").at(i).at("sources");
        INFO(markets[i].id);
        const Config base = repoConfig(sources.at("config").get<std::string>());
        const Json learned =
            Json::parse(web_test::repoFile(sources.at("mixes").get<std::string>()));
        const auto seats = learned.at("learning_seats").get<std::vector<std::size_t>>();
        const auto mixes =
            learned.at("average_mixes").get<std::vector<std::vector<double>>>();
        std::vector<std::size_t> most_played;
        for (const auto& mix : mixes) {
            most_played.push_back(static_cast<std::size_t>(
                std::max_element(mix.begin(), mix.end()) - mix.begin()));
        }
        std::size_t wrong = 0;
        std::size_t other_draws = 0;
        for (std::uint64_t seed = 100'000; seed < 104'000; ++seed) {
            const auto profile = equilibrium::drawProfile(seats, mixes, seed);
            const auto resolved = resolveRun(markets, {markets[i].id, 1.0, seed});
            if (resolved.config !=
                equilibrium::profileConfigs(base, seats, profile, seed).front()) {
                ++wrong;
            }
            if (profile != most_played) {
                ++other_draws;
            }
        }
        CHECK(wrong == 0);
        CHECK(other_draws > 0);
    }
}

TEST_CASE("web data: volatility scales both sigmas as the sensitivity grid does", "[web]") {
    const std::vector<DemoMarket> markets = demoMarkets();
    const auto low = resolveRun(markets, {"fixed-frequent", 0.5, 100'000});
    const auto high = resolveRun(markets, {"fixed-frequent", 2.0, 100'000});
    REQUIRE(low.config);
    REQUIRE(high.config);
    CHECK(low.config->market == repoConfig("configs/phase6/grid/adaptive_m0.5_e3.json").market);
    CHECK(high.config->market == repoConfig("configs/phase6/grid/adaptive_m2_e3.json").market);
    CHECK(low.config->run.seed == 100'000);
}

TEST_CASE("web data: every market carries the failed and repeated spread check", "[web]") {
    const Json file = Json::parse(web_test::dataText());
    const std::string needle =
        "failed its spread check on 200 seeds and passed one approved repeat on 1,000 fresh "
        "seeds";
    std::size_t learned_selective = 0;
    for (const Json& market : file.at("markets")) {
        INFO(market.at("id").get<std::string>());
        bool found = false;
        for (const Json& caveat : market.at("caveats")) {
            found = found || caveat.get<std::string>().find(needle) != std::string::npos;
        }
        CHECK(found);
        if (market.at("id") == "learned-selective") {
            ++learned_selective;
        }
    }
    CHECK(learned_selective == 1);
}

TEST_CASE("web data: requests outside the offer are refused", "[web]") {
    const std::vector<DemoMarket> markets = demoMarkets();
    const auto field = [&markets](const RunRequest& request) {
        const auto resolved = resolveRun(markets, request);
        CHECK_FALSE(resolved.config);
        REQUIRE_FALSE(resolved.errors.empty());
        return resolved.errors.front().field;
    };
    CHECK(field({"nope", 1.0, 100'000}) == "market");
    CHECK(field({"fixed-frequent", 3.0, 100'000}) == "volatility");
    CHECK(field({"fixed-frequent", 1.0, 99'999}) == "seed");
    CHECK(field({"fixed-frequent", 1.0, 1'000'000}) == "seed");
    CHECK(resolveRun(markets, {"fixed-frequent", 1.0, 999'999}).config);
}

TEST_CASE("web data: invalid UTF-8 is an error, not a throw", "[web]") {
    const auto parsed = parseDemoData("{\"markets\": \"\xff\xfe\"}");
    CHECK(parsed.markets.empty());
    REQUIRE_FALSE(parsed.errors.empty());
    CHECK(parsed.errors.front().field == "");
}
