// configs/seeds.json and its loader (ADR-011 s7, Guards).
#include <catch2/catch_test_macros.hpp>

#include <nlohmann/json.hpp>

#include <array>
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <limits>
#include <string>
#include <utility>
#include <vector>

#include "seed_manifest.hpp"

namespace er = equilibrium::runner;
using er::SeedMode;
using Json = nlohmann::json;

namespace {

constexpr std::array<SeedMode, 6> kModes{SeedMode::Learn,    SeedMode::Plumbing,
                                         SeedMode::Pilot,    SeedMode::Shadow,
                                         SeedMode::Evaluate, SeedMode::Deviations};

constexpr std::uint64_t kMax = std::numeric_limits<std::uint64_t>::max();

// The committed file, through the compiled-in path.
er::SeedManifest repoManifest() {
    const auto loaded = er::loadSeedManifest(std::string(er::defaultSeedManifestPath()));
    CAPTURE(loaded.error);
    REQUIRE(loaded.manifest.has_value());
    REQUIRE(loaded.error.empty());
    return *loaded.manifest;
}

std::vector<std::pair<std::uint64_t, std::uint64_t>> pairs(
    const std::vector<er::SeedInterval>& intervals) {
    std::vector<std::pair<std::uint64_t, std::uint64_t>> out;
    for (const er::SeedInterval& i : intervals) {
        out.emplace_back(i.lo, i.hi);
    }
    return out;
}

const std::vector<er::SeedInterval>& intervalsOf(const er::SeedManifest& m, SeedMode mode) {
    return m.modes[static_cast<std::size_t>(mode)];
}

bool accepted(const er::SeedManifest& m, SeedMode mode, std::uint64_t first, std::uint64_t count) {
    return er::checkSeedRange(m, mode, first, count).empty();
}

Json validDocument() {
    return Json::parse(R"({"reserved": [[100, 199]], "test_from": 1000,
        "modes": {"learn": [[1, 2]], "plumbing": [[3, 4]], "pilot": [[5, 6]],
                  "shadow": [[7, 8]], "evaluate": [[9, 10]], "deviations": [[11, 12]]}})");
}

}  // namespace

TEST_CASE("seed manifest: the committed file holds the ADR-011 and ADR-012 intervals",
          "[seed_manifest]") {
    using P = std::vector<std::pair<std::uint64_t, std::uint64_t>>;
    const er::SeedManifest m = repoManifest();
    CHECK(pairs(m.reserved) == P{{50000, 50999}, {51000, 59999}});
    CHECK(m.test_from == 1000000);
    // Phase 6 headline test only: removed after the final reading.
    REQUIRE(m.test_interval.has_value());
    CHECK(m.test_interval->lo == 1000000);
    CHECK(m.test_interval->hi == 1039699);
    for (const SeedMode mode : kModes) {
        CAPTURE(static_cast<int>(mode));
        CHECK(accepted(m, mode, 1000000, 39700) == (mode == SeedMode::Evaluate));
        CHECK(!accepted(m, mode, 1039699, 2));
        CHECK(!accepted(m, mode, 1100000, 1));  // the void block
    }
    CHECK(pairs(intervalsOf(m, SeedMode::Learn)) == P{{60000, 99999}});
    CHECK(pairs(intervalsOf(m, SeedMode::Plumbing)) == P{{1600, 1699}, {1950, 1999}});
    CHECK(pairs(intervalsOf(m, SeedMode::Pilot)) == P{{1500, 1599}, {2800, 2899}});
    CHECK(pairs(intervalsOf(m, SeedMode::Shadow)) ==
          P{{1200, 1299}, {1400, 1499}, {1900, 1949}, {2600, 2699}});
    CHECK(pairs(intervalsOf(m, SeedMode::Evaluate)) ==
          P{{51200, 51399}, {2900, 3499}, {3700, 3899}, {4100, 5099}});
    CHECK(pairs(intervalsOf(m, SeedMode::Deviations)) == P{{51200, 51399}, {3700, 3899}});

    std::ifstream in(std::string(er::defaultSeedManifestPath()), std::ios::binary);
    const std::string bytes{std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>()};
    CHECK(!bytes.empty());
    CHECK(m.text == bytes);
}

TEST_CASE("seed manifest: the void block 51,400-51,599 is in no mode", "[seed_manifest]") {
    const er::SeedManifest m = repoManifest();
    for (const SeedMode mode : kModes) {
        CAPTURE(static_cast<int>(mode));
        for (const er::SeedInterval& i : intervalsOf(m, mode)) {
            CHECK((i.hi < 51400 || i.lo > 51599));
        }
        CHECK(!accepted(m, mode, 51400, 1));
        CHECK(!accepted(m, mode, 51599, 1));
        CHECK(!accepted(m, mode, 51400, 200));
    }
}

TEST_CASE("seed manifest: both ends of every interval are accepted and one past is refused",
          "[seed_manifest]") {
    const er::SeedManifest m = repoManifest();
    for (const SeedMode mode : kModes) {
        for (const er::SeedInterval& i : intervalsOf(m, mode)) {
            CAPTURE(static_cast<int>(mode), i.lo, i.hi);
            const std::uint64_t n = i.hi - i.lo + 1;
            CHECK(accepted(m, mode, i.lo, 1));
            CHECK(accepted(m, mode, i.hi, 1));
            CHECK(accepted(m, mode, i.lo, n));
            CHECK(!accepted(m, mode, i.lo - 1, 1));
            CHECK(!accepted(m, mode, i.hi + 1, 1));
            CHECK(!accepted(m, mode, i.lo - 1, 2));
            CHECK(!accepted(m, mode, i.hi, 2));
            CHECK(!accepted(m, mode, i.lo, n + 1));
        }
    }
}

TEST_CASE("seed manifest: a range across two intervals is refused", "[seed_manifest]") {
    const er::SeedManifest m = repoManifest();
    CHECK(!accepted(m, SeedMode::Shadow, 1299, 102));   // 1299..1400
    CHECK(!accepted(m, SeedMode::Shadow, 1200, 750));   // 1200..1949
    CHECK(!accepted(m, SeedMode::Plumbing, 1699, 252));  // 1699..1950

    // Adjacent intervals are still two intervals.
    Json j = validDocument();
    j["modes"]["learn"] = Json::parse("[[1, 2], [3, 4]]");
    const auto parsed = er::parseSeedManifest(j.dump());
    REQUIRE(parsed.manifest.has_value());
    CHECK(accepted(*parsed.manifest, SeedMode::Learn, 3, 2));
    CHECK(!accepted(*parsed.manifest, SeedMode::Learn, 2, 2));
}

TEST_CASE("seed manifest: an empty or overflowing range is refused", "[seed_manifest]") {
    const er::SeedManifest m = repoManifest();
    CHECK(!accepted(m, SeedMode::Learn, 60000, 0));
    CHECK(!accepted(m, SeedMode::Learn, 60000, kMax));
    CHECK(!accepted(m, SeedMode::Learn, kMax, 1));
    CHECK(er::checkSeedRange(m, SeedMode::Learn, kMax, 2).find("overflow") != std::string::npos);
    CHECK(er::checkSeedRange(m, SeedMode::Learn, 60000, kMax).find("overflow") !=
          std::string::npos);
}

TEST_CASE("seed manifest: test seeds and reserved blocks override the intervals",
          "[seed_manifest]") {
    Json j = validDocument();
    for (auto& mode : j["modes"]) {
        mode = Json::parse("[[50, 2000]]");
    }
    const auto parsed = er::parseSeedManifest(j.dump());
    REQUIRE(parsed.manifest.has_value());
    const er::SeedManifest& m = *parsed.manifest;  // reserved 100..199, test_from 1000
    for (const SeedMode mode : kModes) {
        CAPTURE(static_cast<int>(mode));
        CHECK(accepted(m, mode, 999, 1));
        CHECK(!accepted(m, mode, 1000, 1));
        CHECK(!accepted(m, mode, 999, 2));
        const bool may_read_reserved =
            mode == SeedMode::Evaluate || mode == SeedMode::Deviations;
        CHECK(accepted(m, mode, 100, 1) == may_read_reserved);
        CHECK(accepted(m, mode, 199, 1) == may_read_reserved);
        CHECK(accepted(m, mode, 99, 2) == may_read_reserved);
        CHECK(accepted(m, mode, 99, 1));
        CHECK(accepted(m, mode, 200, 1));
    }
}

TEST_CASE("seed manifest: the test interval opens test seeds to evaluate only, and only inside it",
          "[seed_manifest]") {
    Json j = validDocument();  // test_from 1000
    for (auto& mode : j["modes"]) {
        mode = Json::parse("[[50, 2000]]");
    }
    j["test_interval"] = Json::parse("[1000, 1199]");
    const auto parsed = er::parseSeedManifest(j.dump());
    REQUIRE(parsed.error == "");
    const er::SeedManifest& m = *parsed.manifest;
    for (const SeedMode mode : kModes) {
        CAPTURE(static_cast<int>(mode));
        const bool evaluate = mode == SeedMode::Evaluate;
        CHECK(accepted(m, mode, 1000, 1) == evaluate);
        CHECK(accepted(m, mode, 1000, 200) == evaluate);
        CHECK(accepted(m, mode, 1199, 1) == evaluate);
        CHECK(!accepted(m, mode, 1200, 1));
        CHECK(!accepted(m, mode, 1000, 201));
        CHECK(!accepted(m, mode, 999, 2));  // partly below the interval
        CHECK(accepted(m, mode, 999, 1));   // below test_from nothing changes
    }

    // An interval that starts later leaves the test seeds before it refused.
    j["test_interval"] = Json::parse("[1100, 1199]");
    const auto later = er::parseSeedManifest(j.dump());
    REQUIRE(later.manifest.has_value());
    CHECK(accepted(*later.manifest, SeedMode::Evaluate, 1100, 100));
    CHECK(!accepted(*later.manifest, SeedMode::Evaluate, 1000, 1));
    CHECK(!accepted(*later.manifest, SeedMode::Evaluate, 1099, 2));
}

TEST_CASE("seed manifest: a bad test interval is refused", "[seed_manifest]") {
    for (const char* bad : {"[999, 1199]", "[1199, 1000]", "[1000]", "[1000, 1100, 1199]",
                            "[[1000, 1199]]", "[1000, \"1199\"]", "1000", "null"}) {
        CAPTURE(bad);
        Json j = validDocument();
        j["test_interval"] = Json::parse(bad);
        const auto result = er::parseSeedManifest(j.dump());
        CHECK(!result.manifest.has_value());
        CHECK(result.error.find("test_interval") != std::string::npos);
    }
}

TEST_CASE("seed manifest: the parser is strict", "[seed_manifest]") {
    REQUIRE(er::parseSeedManifest(validDocument().dump()).manifest.has_value());

    std::vector<std::string> bad{"", "{", "[]", "null", "3"};
    const auto mutated = [&bad](const auto& change) {
        Json j = validDocument();
        change(j);
        bad.push_back(j.dump());
    };
    mutated([](Json& j) { j["extra"] = 1; });
    mutated([](Json& j) { j.erase("reserved"); });
    mutated([](Json& j) { j.erase("test_from"); });
    mutated([](Json& j) { j.erase("modes"); });
    mutated([](Json& j) { j["modes"]["gate"] = Json::array(); });
    mutated([](Json& j) { j["modes"][""] = Json::array(); });  // no key is optional there
    mutated([](Json& j) { j[""] = 1; });
    mutated([](Json& j) { j["modes"].erase("shadow"); });
    mutated([](Json& j) { j["modes"] = Json::array(); });
    mutated([](Json& j) { j["test_from"] = "1000"; });
    mutated([](Json& j) { j["test_from"] = -1; });
    mutated([](Json& j) { j["test_from"] = 1000.0; });
    mutated([](Json& j) { j["reserved"] = 100; });
    mutated([](Json& j) { j["modes"]["learn"] = Json::object(); });
    for (const char* interval : {"[1]", "[1, 2, 3]", "[1.5, 2]", "[1, \"2\"]", "[-1, 2]",
                                 "[true, 2]", "1", "[2, 1]"}) {
        mutated(
            [interval](Json& j) { j["modes"]["learn"] = Json::array({Json::parse(interval)}); });
        mutated([interval](Json& j) { j["reserved"] = Json::array({Json::parse(interval)}); });
    }
    mutated([](Json& j) { j["modes"]["learn"] = Json::parse("[[1, 5], [5, 9]]"); });
    mutated([](Json& j) { j["modes"]["learn"] = Json::parse("[[10, 20], [1, 15]]"); });
    mutated([](Json& j) { j["reserved"] = Json::parse("[[100, 199], [150, 160]]"); });

    for (const std::string& text : bad) {
        CAPTURE(text);
        const auto result = er::parseSeedManifest(text);
        CHECK(!result.manifest.has_value());
        CHECK(!result.error.empty());
    }
}

TEST_CASE("seed manifest: a file that cannot be read gives an error", "[seed_manifest]") {
    const std::filesystem::path missing =
        std::filesystem::temp_directory_path() / "eq_no_such_seeds.json";
    const auto result = er::loadSeedManifest(missing.string());
    CHECK(!result.manifest.has_value());
    CHECK(result.error.find("eq_no_such_seeds.json") != std::string::npos);
}
