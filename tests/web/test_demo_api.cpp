// DemoApi: JSON in and out (ADR-013). Demo seeds 100,000-999,999.
#include <catch2/catch_test_macros.hpp>

#include <cstddef>
#include <cstdint>
#include <string>
#include <vector>

#include <nlohmann/json.hpp>

#include "equilibrium_io/config_json.hpp"
#include "equilibrium_web/demo_api.hpp"
#include "web_test_support.hpp"

using equilibrium::web::DemoApi;
using Json = nlohmann::json;

namespace {

DemoApi loadedApi() {
    DemoApi api;
    const Json reply = Json::parse(api.load(web_test::dataText()));
    REQUIRE_FALSE(reply.contains("errors"));
    return api;
}

std::string request(const std::string& market, std::uint64_t seed) {
    return Json{{"market", market}, {"volatility", 1}, {"seed", seed}}.dump();
}

std::string startRequest(const std::string& market, std::uint64_t seed, std::uint32_t followed) {
    return Json{{"market", market}, {"volatility", 1}, {"seed", seed}, {"followed", followed}}
        .dump();
}

Json finalStates(const Json& agents, const char* inventory, const char* cash,
                 const char* pnl_mid, const char* pnl_fund) {
    Json out = Json::array();
    for (const Json& a : agents) {
        out.push_back({a.at("agent"), a.at(inventory), a.at(cash), a.at(pnl_mid),
                       a.at(pnl_fund), a.at("volume"), a.at("fills")});
    }
    return out;
}

}  // namespace

TEST_CASE("web api: load lists the markets and their agent types", "[web]") {
    DemoApi api;
    const Json reply = Json::parse(api.load(web_test::dataText()));
    REQUIRE(reply.at("markets").size() == 4);
    const Json& first = reply.at("markets").at(0);
    CHECK(first.at("id") == "fixed-frequent");
    CHECK(first.at("agent_types") ==
          Json({"noise", "informed_trader", "informed_trader", "informed_trader",
                "institutional_trader", "competitive_dealer", "fixed_spread_maker",
                "fixed_spread_maker", "fixed_spread_maker"}));
}

TEST_CASE("web api: start describes the config being run", "[web]") {
    DemoApi api = loadedApi();
    const Json reply = Json::parse(api.start(startRequest("learned-frequent", 100'000, 5)));
    REQUIRE_FALSE(reply.contains("errors"));

    const auto parsed = equilibrium::web::parseDemoData(web_test::dataText());
    const auto resolved =
        equilibrium::web::resolveRun(parsed.markets, {"learned-frequent", 1.0, 100'000});
    REQUIRE(resolved.config);
    const Json seats = Json::parse(equilibrium::io::toJson(*resolved.config)).at("seats");
    const Json& agents = reply.at("agents");
    REQUIRE(agents.size() == seats.size() + 1);
    CHECK(agents.at(0) == Json{{"agent", 0}, {"type", "noise"}});
    for (std::size_t i = 0; i < seats.size(); ++i) {
        Json expected = seats.at(i);
        expected["agent"] = i + 1;
        CHECK(agents.at(i + 1) == expected);
    }
    const Json& snapshot = reply.at("snapshot");
    CHECK(snapshot.at("step") == 0);
    CHECK(snapshot.at("total_steps") == 10'000);
    CHECK(snapshot.at("status") == "running");
    CHECK(snapshot.at("regime") == "quiet");
    CHECK(snapshot.at("followed") == 5);
}

TEST_CASE("web api: follow changes the account and not the step", "[web]") {
    DemoApi api = loadedApi();
    REQUIRE_FALSE(
        Json::parse(api.start(startRequest("fixed-frequent", 100'001, 5))).contains("errors"));
    Json at50 = Json::parse(api.advance(50));
    CHECK(at50.at("step") == 50);
    CHECK(Json::parse(api.advance(0)) == at50);
    CHECK(Json::parse(api.advance(-3)) == at50);
    const Json followed = Json::parse(api.follow(6));
    CHECK(followed.at("followed") == 6);
    CHECK(followed.at("step") == 50);
    const Json refused = Json::parse(api.follow(9));
    CHECK(refused.at("errors").at(0).at("field") == "agent");
    CHECK(Json::parse(api.advance(0)) == followed);
    // A refused start and a failed load leave the run as it was.
    CHECK(Json::parse(api.start(startRequest("fixed-frequent", 100'001, 9))).contains("errors"));
    CHECK(Json::parse(api.load("{}")).contains("errors"));
    CHECK(Json::parse(api.advance(0)) == followed);
    // A second load ends the run.
    REQUIRE_FALSE(Json::parse(api.load(web_test::dataText())).contains("errors"));
    CHECK(Json::parse(api.advance(1)).contains("errors"));
}

TEST_CASE("web api: a finished live run ends where runMarket does", "[web]") {
    DemoApi api = loadedApi();
    for (const std::string market : {"fixed-frequent", "learned-selective"}) {
        INFO(market);
        const std::string batch = request(market, 100'002);
        const std::string before = api.runMarket(batch);
        REQUIRE_FALSE(Json::parse(api.start(startRequest(market, 100'002, 5))).contains("errors"));
        REQUIRE_FALSE(Json::parse(api.advance(333)).contains("errors"));
        const Json midway = Json::parse(api.advance(0));
        CHECK(api.runMarket(batch) == before);
        CHECK(Json::parse(api.advance(0)) == midway);
        const Json end = Json::parse(api.advance(1'000'000));
        CHECK(end.at("step") == end.at("total_steps"));
        const Json run = Json::parse(before);
        CHECK(run.at("seed") == 100'002);
        CHECK(run.at("halted") == false);
        CHECK(run.at("diverged") == false);
        CHECK(finalStates(end.at("agents"), "inventory", "cash", "pnl_mid", "pnl_fund") ==
              finalStates(run.at("agents"), "final_inventory", "final_cash", "final_pnl_mid",
                          "final_pnl_fund"));
    }
}

TEST_CASE("web api: bad inputs are refused with a field and leave the api working", "[web]") {
    const Json table = Json::parse(web_test::repoFile("tests/fixtures/web/bad_inputs.json"));
    REQUIRE_FALSE(table.empty());
    const std::string good = startRequest("fixed-frequent", 100'003, 1);
    for (const Json& bad : table) {
        INFO(bad.at("name").get<std::string>());
        const std::string call = bad.at("call").get<std::string>();
        const Json& input = bad.at("input");
        DemoApi api;
        if (bad.at("loaded").get<bool>()) {
            api = loadedApi();
        }
        std::string text;
        if (call == "load") {
            text = api.load(input.get<std::string>());
        } else if (call == "start") {
            text = api.start(input.get<std::string>());
        } else if (call == "run_market") {
            text = api.runMarket(input.get<std::string>());
        } else if (call == "advance") {
            text = api.advance(input.get<std::int32_t>());
        } else {
            REQUIRE(call == "follow");
            text = api.follow(input.get<std::uint32_t>());
        }
        const Json reply = Json::parse(text);
        REQUIRE(reply.contains("errors"));
        REQUIRE_FALSE(reply.at("errors").empty());
        CHECK(reply.at("errors").at(0).at("field") == bad.at("field"));
        CHECK(reply.at("errors").at(0).at("message").is_string());

        if (!bad.at("loaded").get<bool>()) {
            api = loadedApi();
        }
        CHECK_FALSE(Json::parse(api.start(good)).contains("errors"));
        CHECK_FALSE(Json::parse(api.advance(5)).contains("errors"));
    }
}

TEST_CASE("web api: invalid UTF-8 in a request is an error", "[web]") {
    DemoApi api = loadedApi();
    const Json reply = Json::parse(
        api.runMarket("{\"market\":\"\xff\",\"volatility\":1,\"seed\":100000}"));
    CHECK(reply.at("errors").at(0).at("field") == "");
}
