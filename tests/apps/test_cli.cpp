#include <catch2/catch_test_macros.hpp>

#include <array>
#include <cstddef>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

#include "cli.hpp"

using equilibrium::runner::CliParseResult;
using equilibrium::runner::parseArgs;
using equilibrium::runner::usageText;

namespace {
template <std::size_t N>
CliParseResult parse(const std::array<std::string_view, N>& args) {
    return parseArgs(args);
}
}  // namespace

TEST_CASE("parseArgs accepts --help", "[cli]") {
    const auto r = parse(std::array<std::string_view, 1>{"--help"});
    CHECK(r.error.empty());
    CHECK(r.options.help);
    CHECK_FALSE(r.options.version);
}

TEST_CASE("parseArgs accepts -h", "[cli]") {
    const auto r = parse(std::array<std::string_view, 1>{"-h"});
    CHECK(r.error.empty());
    CHECK(r.options.help);
    CHECK_FALSE(r.options.version);
}

TEST_CASE("parseArgs accepts --version", "[cli]") {
    const auto r = parse(std::array<std::string_view, 1>{"--version"});
    CHECK(r.error.empty());
    CHECK(r.options.version);
    CHECK_FALSE(r.options.help);
}

TEST_CASE("parseArgs rejects an unknown flag and names it", "[cli]") {
    const auto r = parse(std::array<std::string_view, 1>{"--bogus"});
    CHECK_FALSE(r.error.empty());
    CHECK(r.error.find("--bogus") != std::string::npos);
    CHECK_FALSE(r.options.help);
    CHECK_FALSE(r.options.version);
}

TEST_CASE("parseArgs treats no arguments as an error pointing to --help", "[cli]") {
    const auto r = parseArgs(std::span<const std::string_view>{});
    CHECK_FALSE(r.error.empty());
    CHECK(r.error.find("--help") != std::string::npos);
}

TEST_CASE("usageText documents the files of a full run, parents.csv with its columns", "[cli]") {
    const std::string text = usageText();
    CHECK(text.find("parents.csv") != std::string::npos);
    for (const char* column : {"unfilled_qty", "filled_notional", "arrival_reference"}) {
        INFO("column " << column);
        CHECK(text.find(column) != std::string::npos);
    }
}

TEST_CASE("parseArgs rejects a known flag followed by an unknown one", "[cli]") {
    const auto r = parse(std::array<std::string_view, 2>{"--version", "--nope"});
    CHECK_FALSE(r.error.empty());
    CHECK(r.error.find("--nope") != std::string::npos);
}

TEST_CASE("usageText starts with Usage: runner and lists the working options", "[cli]") {
    const std::string text = usageText();
    CHECK(text.rfind("Usage: runner", 0) == 0);
    CHECK(text.find("--help") != std::string::npos);
    CHECK(text.find("--version") != std::string::npos);
    CHECK(text.find("--config <path>") != std::string::npos);
}

TEST_CASE("parseArgs accepts --config with a path", "[cli]") {
    const auto r = parse(std::array<std::string_view, 2>{"--config", "some/file.json"});
    CHECK(r.error.empty());
    REQUIRE(r.options.config_path.has_value());
    CHECK(*r.options.config_path == "some/file.json");
    CHECK_FALSE(r.options.help);
    CHECK_FALSE(r.options.version);
}

TEST_CASE("parseArgs leaves config_path empty when --config is absent", "[cli]") {
    const auto r = parse(std::array<std::string_view, 1>{"--version"});
    CHECK_FALSE(r.options.config_path.has_value());
}

TEST_CASE("parseArgs rejects --config with no value", "[cli]") {
    const auto r = parse(std::array<std::string_view, 1>{"--config"});
    CHECK_FALSE(r.error.empty());
    CHECK(r.error.find("--config") != std::string::npos);
    CHECK_FALSE(r.options.config_path.has_value());
}

TEST_CASE("parseArgs rejects --config given twice", "[cli]") {
    const auto r =
        parse(std::array<std::string_view, 4>{"--config", "a.json", "--config", "b.json"});
    CHECK_FALSE(r.error.empty());
    CHECK(r.error.find("--config") != std::string::npos);
    CHECK_FALSE(r.options.config_path.has_value());
}

TEST_CASE("parseArgs accepts --config together with --help", "[cli]") {
    const auto r = parse(std::array<std::string_view, 3>{"--config", "x", "--help"});
    CHECK(r.error.empty());
    CHECK(r.options.help);
    REQUIRE(r.options.config_path.has_value());
    CHECK(*r.options.config_path == "x");
}

TEST_CASE("parseArgs takes the token after --config as its value, even if flag-like", "[cli]") {
    const auto r = parse(std::array<std::string_view, 2>{"--config", "--help"});
    CHECK(r.error.empty());
    CHECK_FALSE(r.options.help);
    REQUIRE(r.options.config_path.has_value());
    CHECK(*r.options.config_path == "--help");
}

// ---- run mode flags (T8b) ----

namespace {
template <typename... Args>
CliParseResult parseList(Args... args) {
    const std::array<std::string_view, sizeof...(Args)> list{std::string_view(args)...};
    return parseArgs(list);
}

void checkErrorNames(const CliParseResult& r, const char* flag) {
    CHECK_FALSE(r.error.empty());
    CHECK(r.error.find(flag) != std::string::npos);
}
}  // namespace

TEST_CASE("parseArgs accepts every run flag", "[cli]") {
    const auto r = parseList("--config", "c.json", "--out", "dir", "--seed", "42", "--steps",
                             "200", "--log", "summary");
    CHECK(r.error.empty());
    REQUIRE(r.options.out_dir.has_value());
    CHECK(*r.options.out_dir == "dir");
    REQUIRE(r.options.seed.has_value());
    CHECK(*r.options.seed == 42U);
    CHECK_FALSE(r.options.seeds.has_value());
    REQUIRE(r.options.steps.has_value());
    CHECK(*r.options.steps == 200);
    REQUIRE(r.options.log.has_value());
    CHECK(*r.options.log == equilibrium::runner::LogMode::Summary);
}

TEST_CASE("parseArgs accepts --seeds as an inclusive range", "[cli]") {
    const auto r = parseList("--config", "c.json", "--out", "dir", "--seeds", "5..9");
    CHECK(r.error.empty());
    REQUIRE(r.options.seeds.has_value());
    CHECK(r.options.seeds->first == 5U);
    CHECK(r.options.seeds->last == 9U);
    CHECK_FALSE(r.options.seed.has_value());
}

TEST_CASE("parseArgs accepts a one-element range and the largest allowed range", "[cli]") {
    const auto one = parseList("--config", "c", "--out", "d", "--seeds", "7..7");
    CHECK(one.error.empty());
    const auto big = parseList("--config", "c", "--out", "d", "--seeds", "1..100000");
    CHECK(big.error.empty());
    const auto huge = parseList("--config", "c", "--out", "d", "--seeds", "1..100001");
    checkErrorNames(huge, "--seeds");
}

TEST_CASE("parseArgs accepts --log full and leaves log unset by default", "[cli]") {
    const auto full = parseList("--config", "c", "--out", "d", "--log", "full");
    CHECK(full.error.empty());
    REQUIRE(full.options.log.has_value());
    CHECK(*full.options.log == equilibrium::runner::LogMode::Full);
    const auto none = parseList("--config", "c", "--out", "d");
    CHECK(none.error.empty());
    CHECK_FALSE(none.options.log.has_value());
}

TEST_CASE("parseArgs accepts the largest uint64 seed", "[cli]") {
    const auto r = parseList("--config", "c", "--out", "d", "--seed", "18446744073709551615");
    CHECK(r.error.empty());
    REQUIRE(r.options.seed.has_value());
    CHECK(*r.options.seed == 18446744073709551615ULL);
}

TEST_CASE("parseArgs rejects a missing value for each run flag", "[cli]") {
    checkErrorNames(parseList("--config", "c", "--out"), "--out");
    checkErrorNames(parseList("--config", "c", "--out", "d", "--seed"), "--seed");
    checkErrorNames(parseList("--config", "c", "--out", "d", "--seeds"), "--seeds");
    checkErrorNames(parseList("--config", "c", "--out", "d", "--steps"), "--steps");
    checkErrorNames(parseList("--config", "c", "--out", "d", "--log"), "--log");
}

TEST_CASE("parseArgs rejects malformed numbers and names the flag", "[cli]") {
    for (const char* bad : {"", "abc", "12x", " 5", "5 ", "-3", "+3", "0x10", "1.5",
                            "18446744073709551616"}) {
        INFO("value '" << bad << "'");
        checkErrorNames(parseList("--config", "c", "--out", "d", "--seed", bad), "--seed");
    }
    for (const char* bad : {"", "abc", "12x", "-3", "+3", "9223372036854775808"}) {
        INFO("value '" << bad << "'");
        checkErrorNames(parseList("--config", "c", "--out", "d", "--steps", bad), "--steps");
    }
}

TEST_CASE("parseArgs takes --steps up to the int64 maximum, the range is validate's job", "[cli]") {
    const auto zero = parseList("--config", "c", "--out", "d", "--steps", "0");
    CHECK(zero.error.empty());
    REQUIRE(zero.options.steps.has_value());
    CHECK(*zero.options.steps == 0);
    const auto big = parseList("--config", "c", "--out", "d", "--steps", "9223372036854775807");
    CHECK(big.error.empty());
}

TEST_CASE("parseArgs rejects malformed --seeds ranges", "[cli]") {
    for (const char* bad : {"5", "5..", "..9", "..", "9..5", "a..b", "5...9", "5.9", "-1..4",
                            "1..-4", "5-9", "5..9..11",
                            "18446744073709551615..18446744073709551616"}) {
        INFO("value '" << bad << "'");
        checkErrorNames(parseList("--config", "c", "--out", "d", "--seeds", bad), "--seeds");
    }
}

TEST_CASE("parseArgs rejects an unknown --log value", "[cli]") {
    for (const char* bad : {"verbose", "", "FULL", "Summary"}) {
        INFO("value '" << bad << "'");
        checkErrorNames(parseList("--config", "c", "--out", "d", "--log", bad), "--log");
    }
}

TEST_CASE("parseArgs rejects --seed together with --seeds", "[cli]") {
    const auto r = parseList("--config", "c", "--out", "d", "--seed", "1", "--seeds", "1..3");
    CHECK_FALSE(r.error.empty());
    CHECK(r.error.find("--seed") != std::string::npos);
    CHECK(r.error.find("--seeds") != std::string::npos);
    const auto reversed =
        parseList("--config", "c", "--out", "d", "--seeds", "1..3", "--seed", "1");
    CHECK_FALSE(reversed.error.empty());
}

TEST_CASE("parseArgs rejects run flags without --out", "[cli]") {
    for (const char* flag : {"--seed", "--seeds", "--steps", "--log"}) {
        const char* value = std::string_view(flag) == "--seeds" ? "1..2"
                            : std::string_view(flag) == "--log" ? "full"
                                                                : "5";
        INFO("flag " << flag);
        const auto r = parseList("--config", "c.json", flag, value);
        checkErrorNames(r, flag);
        CHECK(r.error.find("requires --out") != std::string::npos);
    }
}

TEST_CASE("parseArgs rejects --out without --config", "[cli]") {
    const auto r = parseList("--out", "dir");
    checkErrorNames(r, "--out");
    CHECK(r.error.find("--config") != std::string::npos);
}

TEST_CASE("parseArgs rejects a repeated run flag", "[cli]") {
    checkErrorNames(parseList("--config", "c", "--out", "a", "--out", "b"), "--out");
    checkErrorNames(parseList("--config", "c", "--out", "d", "--seed", "1", "--seed", "2"),
                    "--seed");
    checkErrorNames(
        parseList("--config", "c", "--out", "d", "--seeds", "1..2", "--seeds", "3..4"), "--seeds");
    checkErrorNames(parseList("--config", "c", "--out", "d", "--steps", "1", "--steps", "2"),
                    "--steps");
    checkErrorNames(parseList("--config", "c", "--out", "d", "--log", "full", "--log", "full"),
                    "--log");
}

TEST_CASE("parseArgs does not know --seats or a mode it has not got", "[cli]") {
    checkErrorNames(parseList("--config", "c", "--out", "d", "--seats", "x"), "--seats");
    checkErrorNames(parseList("--config", "c", "--out", "d", "--mode", "x"), "--mode");
}

TEST_CASE("parseArgs leaves the run options empty when only --config is given", "[cli]") {
    const auto r = parseList("--config", "c.json");
    CHECK(r.error.empty());
    CHECK_FALSE(r.options.out_dir.has_value());
    CHECK_FALSE(r.options.seed.has_value());
    CHECK_FALSE(r.options.seeds.has_value());
    CHECK_FALSE(r.options.steps.has_value());
    CHECK_FALSE(r.options.log.has_value());
}

TEST_CASE("usageText lists the run flags", "[cli]") {
    const std::string text = usageText();
    for (const char* flag : {"--out <dir>", "--seed <n>", "--seeds <a>..<b>", "--steps <n>",
                             "--log full|summary"}) {
        INFO("flag " << flag);
        CHECK(text.find(flag) != std::string::npos);
    }
}

namespace {

using Args = std::vector<std::string_view>;

CliParseResult parseVector(const Args& args) { return parseArgs(args); }

const Args kLearn{"--mode",     "learn", "--config", "c", "--learn", "l",
                  "--episodes", "5",     "--out",    "d"};
const Args kPilot{"--mode", "pilot", "--config", "c",       "--learning-seats", "4,5",
                  "--eta",  "0",     "--seeds",  "1500..1599", "--out",         "d"};
const Args kEvaluate{"--mode",  "evaluate", "--config", "c", "--mixes", "m",
                     "--seeds", "1..2",     "--out",    "d"};
const Args kFrozen{"--mode",  "deviations", "--source", "frozen", "--config", "c",
                   "--mixes", "m",          "--seeds",  "1..2",   "--out",    "d"};
const Args kJoint{"--mode",          "deviations", "--source", "joint", "--config", "c",
                  "--episodes-file", "e",          "--seeds",  "1..2",  "--out",    "d"};

Args with(Args args, const Args& extra) {
    args.insert(args.end(), extra.begin(), extra.end());
    return args;
}

// args without the flag and its value.
Args without(Args args, std::string_view flag) {
    for (std::size_t i = 0; i + 1 < args.size(); ++i) {
        if (args[i] == flag) {
            args.erase(args.begin() + static_cast<std::ptrdiff_t>(i),
                       args.begin() + static_cast<std::ptrdiff_t>(i) + 2);
            break;
        }
    }
    return args;
}

}  // namespace

TEST_CASE("parseArgs accepts every 4c mode with its flags", "[cli]") {
    const auto learn = parseVector(with(kLearn, {"--threads", "4", "--plumbing",
                                                 "--expect-config-hash", "ab",
                                                 "--expect-learn-hash", "cd"}));
    REQUIRE(learn.error == "");
    CHECK(learn.options.mode == equilibrium::runner::RunnerMode::Learn);
    CHECK(learn.options.learn_path == "l");
    CHECK(learn.options.episodes == 5);
    CHECK(learn.options.threads == 4U);
    CHECK(learn.options.plumbing);
    CHECK(learn.options.expect_config_hash == "ab");
    CHECK(learn.options.expect_learn_hash == "cd");

    const auto pilot = parseVector(kPilot);
    REQUIRE(pilot.error == "");
    CHECK(pilot.options.mode == equilibrium::runner::RunnerMode::Pilot);
    CHECK(pilot.options.learning_seats == std::vector<std::size_t>{4, 5});
    CHECK(pilot.options.eta == 0.0);
    REQUIRE(pilot.options.seeds.has_value());
    CHECK(pilot.options.seeds->last == 1599);

    const auto evaluate = parseVector(with(kEvaluate, {"--log", "summary", "--plumbing"}));
    REQUIRE(evaluate.error == "");
    CHECK(evaluate.options.mixes_path == "m");

    const auto frozen = parseVector(kFrozen);
    REQUIRE(frozen.error == "");
    CHECK(frozen.options.source == equilibrium::runner::DeviationSource::Frozen);
    const auto joint = parseVector(kJoint);
    REQUIRE(joint.error == "");
    CHECK(joint.options.source == equilibrium::runner::DeviationSource::Joint);
    CHECK(joint.options.episodes_path == "e");
}

TEST_CASE("parseArgs refuses a missing flag of a 4c mode", "[cli]") {
    const std::vector<std::pair<Args, std::vector<std::string_view>>> required{
        {kLearn, {"--config", "--learn", "--episodes", "--out"}},
        {kPilot, {"--config", "--learning-seats", "--eta", "--seeds", "--out"}},
        {kEvaluate, {"--config", "--mixes", "--seeds", "--out"}},
        {kFrozen, {"--config", "--source", "--mixes", "--seeds", "--out"}},
        {kJoint, {"--config", "--source", "--episodes-file", "--seeds", "--out"}},
    };
    for (const auto& [args, flags] : required) {
        for (const std::string_view flag : flags) {
            INFO(args[1] << " without " << flag);
            const auto r = parseVector(without(args, flag));
            CHECK(r.error.find(flag) != std::string::npos);
        }
    }
}

TEST_CASE("parseArgs refuses a flag that a 4c mode does not take", "[cli]") {
    const std::vector<std::pair<Args, Args>> foreign{
        {kLearn, {"--seeds", "1..2"}},
        {kLearn, {"--seed", "1"}},
        {kLearn, {"--steps", "5"}},
        {kLearn, {"--log", "full"}},
        {kLearn, {"--mixes", "m"}},
        {kPilot, {"--plumbing"}},
        {kPilot, {"--learn", "l"}},
        {kPilot, {"--expect-learn-hash", "ab"}},
        {kEvaluate, {"--source", "frozen"}},
        {kEvaluate, {"--episodes-file", "e"}},
        {kEvaluate, {"--eta", "0"}},
        {kEvaluate, {"--steps", "5"}},
        {kFrozen, {"--episodes-file", "e"}},
        {kFrozen, {"--log", "full"}},
        {kJoint, {"--mixes", "m"}},
    };
    for (const auto& [args, extra] : foreign) {
        INFO(args[1] << " with " << extra[0]);
        const auto r = parseVector(with(args, extra));
        CHECK(r.error.find(extra[0]) != std::string::npos);
        CHECK_FALSE(r.options.mode.has_value());
    }
    // None of them means anything without --mode.
    for (const Args& extra : std::vector<Args>{{"--plumbing"},
                                               {"--learn", "l"},
                                               {"--threads", "2"},
                                               {"--mixes", "m"},
                                               {"--expect-config-hash", "ab"}}) {
        INFO(extra[0]);
        const auto r = parseVector(with({"--config", "c", "--out", "d"}, extra));
        CHECK(r.error.find(extra[0]) != std::string::npos);
    }
}

TEST_CASE("parseArgs rejects malformed values of the 4c flags", "[cli]") {
    const std::vector<std::pair<std::string_view, std::string_view>> bad{
        {"--episodes", "0"},       {"--episodes", "40001"}, {"--episodes", "-1"},
        {"--threads", "0"},        {"--threads", "257"},    {"--threads", "x"},
    };
    for (const auto& [flag, value] : bad) {
        INFO(flag << " " << value);
        const Args args = with(without(kLearn, flag), {flag, value});
        CHECK(parseVector(args).error.find(flag) != std::string::npos);
    }
    for (const auto& [flag, value] : std::vector<std::pair<std::string_view, std::string_view>>{
             {"--learning-seats", ""},
             {"--learning-seats", "4,"},
             {"--learning-seats", "4,,5"},
             {"--learning-seats", "-4"},
             {"--eta", ""},
             {"--eta", "1x"}}) {
        INFO(flag << " " << value);
        const Args args = with(without(kPilot, flag), {flag, value});
        CHECK(parseVector(args).error.find(flag) != std::string::npos);
    }
    CHECK(parseVector(with(without(kFrozen, "--source"), {"--source", "mixed"}))
              .error.find("--source") != std::string::npos);
    CHECK(parseVector(with(kLearn, {"--plumbing", "--plumbing"})).error.find("--plumbing") !=
          std::string::npos);
}

TEST_CASE("usageText describes the 4c modes and their flags", "[cli]") {
    const std::string text = usageText();
    for (const char* word :
         {"--mode learn", "--mode pilot", "--mode evaluate", "--mode deviations", "--learn <",
          "--episodes <", "--threads <", "--learning-seats <", "--eta <", "--plumbing",
          "--mixes <", "--episodes-file <", "--source frozen|joint", "--expect-config-hash",
          "--swap <seat>:<half_spread>",
          "--expect-learn-hash", "clip.json", "pilot.json", "quotes.csv", "deviations.jsonl"}) {
        INFO(word);
        CHECK(text.find(word) != std::string::npos);
    }
}

TEST_CASE("parseArgs reads --swap as seat and half-spread", "[cli][swap]") {
    CHECK_FALSE(parseVector(kEvaluate).options.swap.has_value());
    const auto r = parseVector(with(kEvaluate, {"--swap", "4:2"}));
    REQUIRE(r.error == "");
    REQUIRE(r.options.swap.has_value());
    CHECK(r.options.swap->seat == 4);
    CHECK(r.options.swap->half_spread_ticks == 2);
    // The range of the half-spread is the mode's job (validate()).
    for (const std::string_view value : {"0:10000", "0:0", "63:10001"}) {
        INFO(value);
        CHECK(parseVector(with(kEvaluate, {"--swap", value})).error == "");
    }
}

TEST_CASE("parseArgs rejects a malformed or repeated --swap", "[cli][swap]") {
    for (const std::string_view value :
         {"", "4", "4:", ":2", ":", "4:2:3", "4,2", "4=2", "-4:2", "4:-2", "+4:2", "4:+2", " 4:2",
          "4 :2", "4: 2", "4:2 ", "4:2x", "x4:2", "4.0:2", "4:1.5", "0x4:2",
          "18446744073709551616:2", "4:9223372036854775808"}) {
        INFO("'" << value << "'");
        const auto r = parseVector(with(kEvaluate, {"--swap", value}));
        CHECK(r.error.find("--swap") != std::string::npos);
        CHECK_FALSE(r.options.swap.has_value());
    }
    CHECK(parseVector(with(kEvaluate, {"--swap"})).error.find("--swap") != std::string::npos);
    CHECK(parseVector(with(kEvaluate, {"--swap", "4:2", "--swap", "4:2"}))
              .error.find("--swap") != std::string::npos);
}

TEST_CASE("parseArgs takes --swap with --mode evaluate only", "[cli][swap]") {
    for (const Args& args : {kLearn, kPilot, kFrozen, kJoint, Args{"--config", "c"},
                             Args{"--config", "c", "--out", "d"}}) {
        INFO(args[0] << " " << args[1]);
        const auto r = parseVector(with(args, {"--swap", "4:2"}));
        CHECK(r.error.find("--swap") != std::string::npos);
        CHECK_FALSE(r.options.swap.has_value());
    }
}
