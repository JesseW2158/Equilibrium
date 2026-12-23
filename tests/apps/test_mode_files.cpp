// The shared reader of the mixes and episodes files (ADR-011 s8).
#include <catch2/catch_approx.hpp>
#include <catch2/catch_test_macros.hpp>

#include <nlohmann/json.hpp>

#include <cstddef>
#include <functional>
#include <string>
#include <utility>
#include <vector>

#include "mode_files.hpp"

namespace er = equilibrium::runner;
using Json = nlohmann::ordered_json;

namespace {

er::Provenance provenance() {
    er::Provenance p;
    p.learning_seats = {1, 3};
    p.config_hash = "00000000000000aa";
    p.learn_hash = "00000000000000bb";
    p.learning_seed = 17;
    p.scale = 0.1 + 0.2;  // not representable in few digits: must read back exactly
    p.estimator = "edge";
    p.episodes_requested = 3;
    p.git_commit = "abc";
    return p;
}

er::FinalState finalState() {
    er::FinalState state;
    state.complete = true;
    state.episodes_run = 3;
    state.average_mixes = {std::vector<double>(12, 2.0), std::vector<double>(12, 0.0)};
    state.average_mixes[1][4] = 3.0;
    state.average_mixes[1][5] = 1.0;
    state.played_frequencies = state.average_mixes;
    state.cumulative_regrets = state.average_mixes;
    return state;
}

er::EpisodeRecord record(std::int64_t e, std::size_t k0, std::size_t k1, bool voided = false) {
    er::EpisodeRecord r;
    r.episode = e;
    r.seed = 100 + static_cast<std::uint64_t>(e);
    r.profile = {k0, k1};
    r.u = {std::vector<double>(12, 1.5), std::vector<double>(12, -2.0)};
    r.u_other = r.u;
    r.mixes = r.u;
    r.voided = voided;
    return r;
}

std::string episodesText() {
    return er::episodesHeaderLine(provenance()) + er::episodeLine(record(0, 0, 1)) +
           er::episodeLine(record(1, 2, 3, true)) + er::episodeLine(record(2, 4, 5));
}

}  // namespace

TEST_CASE("the mixes file reads back with its provenance and normalized mixes", "[modefiles]") {
    const std::string text = er::finalJson(provenance(), finalState());
    er::MixesFile file;
    REQUIRE(er::parseMixesFile(text, file) == "");
    CHECK(file.provenance == provenance());
    REQUIRE(file.mixes.size() == 2);
    CHECK(file.mixes[0] == std::vector<double>(12, 1.0 / 12.0));
    CHECK(file.mixes[1][4] == 0.75);
    CHECK(file.mixes[1][5] == 0.25);

    // The mark is written only when true.
    CHECK_FALSE(Json::parse(text).contains("synthetic"));
    er::Provenance synthetic = provenance();
    synthetic.synthetic = true;
    REQUIRE(er::parseMixesFile(er::finalJson(synthetic, finalState()), file) == "");
    CHECK(file.provenance.synthetic);
}

TEST_CASE("the mixes file is refused when incomplete or when a weight is not usable",
          "[modefiles]") {
    const std::string good = er::finalJson(provenance(), finalState());
    er::MixesFile file;
    const std::vector<std::pair<std::string, std::function<void(Json&)>>> cases{
        {"incomplete", [](Json& j) { j["complete"] = false; }},
        {"incomplete", [](Json& j) { j.erase("complete"); }},
        {"learn_hash", [](Json& j) { j.erase("learn_hash"); }},
        {"config_hash", [](Json& j) { j["config_hash"] = 4; }},
        {"learning_seats", [](Json& j) { j["learning_seats"] = {1, -3}; }},
        {"average_mixes", [](Json& j) { j["average_mixes"].erase(1); }},
        {"average_mixes", [](Json& j) { j["average_mixes"][0].erase(0); }},
        {"average_mixes", [](Json& j) { j["average_mixes"][0][3] = -0.5; }},
        {"average_mixes", [](Json& j) { j["average_mixes"][0][3] = "1"; }},
        {"average_mixes", [](Json& j) { j["average_mixes"][0][3] = nullptr; }},
        {"average_mixes",
         [](Json& j) { j["average_mixes"][0] = std::vector<double>(12, 0.0); }},
        {"average_mixes",
         [](Json& j) { j["average_mixes"][0] = std::vector<double>(12, 1e308); }},
        {"synthetic", [](Json& j) { j["synthetic"] = "yes"; }},
    };
    for (const auto& [message, mutate] : cases) {
        Json j = Json::parse(good);
        mutate(j);
        INFO(j.dump());
        const std::string error = er::parseMixesFile(j.dump(), file);
        CHECK(error.find(message) != std::string::npos);
    }
    // A truncated or foreign file is a refusal, not a crash.
    for (const std::string& text : {good.substr(0, good.size() / 2), std::string(),
                                    std::string("[1,2]"), std::string("{\"a\":1e999}")}) {
        CHECK(er::parseMixesFile(text, file) != "");
    }
}

TEST_CASE("the episodes file gives the played profiles of its non-voided episodes",
          "[modefiles]") {
    er::EpisodesFile file;
    REQUIRE(er::parseEpisodesFile(episodesText(), file) == "");
    CHECK(file.provenance == provenance());
    CHECK(file.episodes == std::vector<std::size_t>{0, 2});
    CHECK(file.profiles == std::vector<std::vector<std::size_t>>{{0, 1}, {4, 5}});
}

TEST_CASE("the episodes file is incomplete with a truncated or missing line", "[modefiles]") {
    const std::string good = episodesText();
    er::EpisodesFile file;
    const std::string two = er::episodesHeaderLine(provenance()) +
                            er::episodeLine(record(0, 0, 1)) + er::episodeLine(record(1, 2, 3));
    CHECK(er::parseEpisodesFile(two, file).find("incomplete") != std::string::npos);
    CHECK(er::parseEpisodesFile(good.substr(0, good.size() - 10), file).find("incomplete") !=
          std::string::npos);
    CHECK(er::parseEpisodesFile(good + er::episodeLine(record(3, 1, 1)), file) != "");
    CHECK(er::parseEpisodesFile(er::episodesHeaderLine(provenance()), file) != "");
    CHECK(er::parseEpisodesFile("", file) != "");

    // A profile that does not fit the learners, or a line without its voided flag.
    const std::string head = er::episodesHeaderLine(provenance()) +
                             er::episodeLine(record(0, 0, 1)) + er::episodeLine(record(1, 2, 3));
    Json line = Json::parse(er::episodeLine(record(2, 4, 5)));
    Json bad = line;
    bad["profile"] = {4};
    CHECK(er::parseEpisodesFile(head + bad.dump() + "\n", file).find("profile") !=
          std::string::npos);
    bad = line;
    bad["profile"] = {4, 12};
    CHECK(er::parseEpisodesFile(head + bad.dump() + "\n", file).find("profile") !=
          std::string::npos);
    bad = line;
    bad.erase("voided");
    CHECK(er::parseEpisodesFile(head + bad.dump() + "\n", file).find("voided") !=
          std::string::npos);
}
