#include "cli.hpp"

#include <algorithm>
#include <array>
#include <charconv>
#include <cstddef>
#include <string>
#include <system_error>
#include <type_traits>
#include <utility>

namespace equilibrium::runner {

namespace {

// Whole string, decimal digits only: no sign, no space, no prefix, no overflow.
template <typename Int>
bool parseNumber(std::string_view text, Int& out) {
    static_assert(std::is_integral_v<Int>);
    if (text.empty() || text.front() < '0' || text.front() > '9') {
        return false;
    }
    Int value{};
    const auto [ptr, ec] = std::from_chars(text.data(), text.data() + text.size(), value);
    if (ec != std::errc{} || ptr != text.data() + text.size()) {
        return false;
    }
    out = value;
    return true;
}

// A comma-separated list of non-negative integers, at least one.
bool parseList(std::string_view text, std::vector<std::size_t>& out) {
    out.clear();
    while (true) {
        const std::size_t comma = text.find(',');
        std::size_t value = 0;
        if (!parseNumber(text.substr(0, comma), value)) {
            return false;
        }
        out.push_back(value);
        if (comma == std::string_view::npos) {
            return true;
        }
        text.remove_prefix(comma + 1);
    }
}

// The whole string as a double. Its range is checked where it is used.
bool parseDouble(std::string_view text, double& out) {
    const auto [ptr, ec] = std::from_chars(text.data(), text.data() + text.size(), out);
    return !text.empty() && ec == std::errc{} && ptr == text.data() + text.size();
}

// <seat>:<half_spread>, each a plain non-negative integer.
bool parseSwap(std::string_view text, SeatSwap& out) {
    const std::size_t colon = text.find(':');
    return colon != std::string_view::npos && parseNumber(text.substr(0, colon), out.seat) &&
           parseNumber(text.substr(colon + 1), out.half_spread_ticks);
}

bool parseRange(std::string_view text, SeedRange& out) {
    const std::size_t dots = text.find("..");
    if (dots == std::string_view::npos) {
        return false;
    }
    SeedRange range;
    if (!parseNumber(text.substr(0, dots), range.first) ||
        !parseNumber(text.substr(dots + 2), range.last)) {
        return false;
    }
    if (range.first > range.last || range.last - range.first >= kMaxSeedsPerRun) {
        return false;
    }
    out = range;
    return true;
}

// Every flag the parser knows; all but --plumbing take a value.
constexpr std::array<std::string_view, 19> kFlags{
    "--config",   "--out",     "--seed",    "--seeds",          "--steps",
    "--log",      "--mode",    "--learn",   "--episodes",       "--threads",
    "--mixes",    "--source",  "--eta",     "--episodes-file",  "--learning-seats",
    "--plumbing", "--expect-config-hash",   "--expect-learn-hash", "--swap"};

// What each 4c mode needs and what else it allows, beside --mode itself (ADR-011 s8).
struct ModeFlags {
    std::string_view name;
    std::vector<std::string_view> required;
    std::vector<std::string_view> optional;
};

ModeFlags modeFlags(RunnerMode mode, const CliOptions& o) {
    switch (mode) {
        case RunnerMode::Learn:
            return {"learn",
                    {"--config", "--learn", "--episodes", "--out"},
                    {"--threads", "--plumbing", "--expect-config-hash", "--expect-learn-hash"}};
        case RunnerMode::Pilot:
            return {"pilot",
                    {"--config", "--learning-seats", "--eta", "--seeds", "--out"},
                    {"--threads", "--expect-config-hash"}};
        case RunnerMode::Evaluate:
            return {"evaluate",
                    {"--config", "--mixes", "--seeds", "--out"},
                    {"--threads", "--log", "--plumbing", "--expect-config-hash",
                     "--expect-learn-hash", "--swap"}};
        case RunnerMode::Deviations:
            break;
    }
    ModeFlags flags{"deviations",
                    {"--config", "--source", "--seeds", "--out"},
                    {"--threads", "--plumbing", "--expect-config-hash", "--expect-learn-hash"}};
    if (o.source) {
        flags.required.push_back(*o.source == DeviationSource::Frozen ? "--mixes"
                                                                      : "--episodes-file");
    }
    return flags;
}

bool contains(const std::vector<std::string_view>& flags, std::string_view flag) {
    return std::find(flags.begin(), flags.end(), flag) != flags.end();
}

// "" if the flags given fit the mode (or, without --mode, the plain run mode).
std::string checkFlags(const CliOptions& o, const std::vector<std::string_view>& given) {
    if (!o.mode) {
        for (const std::string_view flag : given) {
            const bool plain = flag == "--config" || flag == "--out" || flag == "--seed" ||
                               flag == "--seeds" || flag == "--steps" || flag == "--log";
            if (!plain) {
                return std::string(flag) + " requires --mode";
            }
        }
        return "";
    }
    const ModeFlags flags = modeFlags(*o.mode, o);
    const std::string mode = "--mode " + std::string(flags.name);
    // The missing flags first: what --source asks for depends on --source being there.
    for (const std::string_view flag : flags.required) {
        if (!contains(given, flag)) {
            return mode + " requires " + std::string(flag);
        }
    }
    for (const std::string_view flag : given) {
        if (flag != "--mode" && !contains(flags.required, flag) &&
            !contains(flags.optional, flag)) {
            return mode + " does not take " + std::string(flag);
        }
    }
    return "";
}

}  // namespace

CliParseResult parseArgs(std::span<const std::string_view> args) {
    CliParseResult result;
    CliOptions& o = result.options;
    const auto fail = [&result](std::string message) {
        result.options = CliOptions{};
        result.error = std::move(message);
        return result;
    };
    if (args.empty()) {
        result.error = "no arguments given; see --help";
        return result;
    }
    std::vector<std::string_view> given;  // the flags, each at most once
    for (std::size_t i = 0; i < args.size(); ++i) {
        const std::string_view arg = args[i];
        if (arg == "--help" || arg == "-h") {
            o.help = true;
            continue;
        }
        if (arg == "--version") {
            o.version = true;
            continue;
        }
        if (std::find(kFlags.begin(), kFlags.end(), arg) == kFlags.end()) {
            return fail("unknown argument: " + std::string(arg));
        }
        const std::string flag(arg);
        if (contains(given, arg)) {
            return fail(flag + " given more than once");
        }
        given.push_back(arg);
        if (arg == "--plumbing") {
            o.plumbing = true;
            continue;
        }
        if (i + 1 >= args.size()) {
            return fail(flag + (arg == "--config" ? " requires a path" : " requires a value"));
        }
        const std::string_view value = args[++i];
        const auto bad = [&](const std::string& expected) {
            return fail(flag + ": " + expected + ", got '" + std::string(value) + "'");
        };
        if (arg == "--config") {
            o.config_path = std::string(value);
        } else if (arg == "--out") {
            o.out_dir = std::string(value);
        } else if (arg == "--seed") {
            std::uint64_t seed = 0;
            if (!parseNumber(value, seed)) {
                return fail("--seed: not an unsigned 64-bit integer: '" + std::string(value) + "'");
            }
            o.seed = seed;
        } else if (arg == "--seeds") {
            SeedRange range;
            if (!parseRange(value, range)) {
                return fail("--seeds: expected <a>..<b> with a <= b and at most " +
                            std::to_string(kMaxSeedsPerRun) + " seeds, got '" +
                            std::string(value) + "'");
            }
            o.seeds = range;
        } else if (arg == "--steps") {
            std::int64_t steps = 0;
            if (!parseNumber(value, steps)) {
                return fail("--steps: not a non-negative 64-bit integer: '" +
                            std::string(value) + "'");
            }
            o.steps = steps;
        } else if (arg == "--log") {
            if (value == "full") {
                o.log = LogMode::Full;
            } else if (value == "summary") {
                o.log = LogMode::Summary;
            } else {
                return bad("expected full or summary");
            }
        } else if (arg == "--mode") {
            if (value == "learn") {
                o.mode = RunnerMode::Learn;
            } else if (value == "pilot") {
                o.mode = RunnerMode::Pilot;
            } else if (value == "evaluate") {
                o.mode = RunnerMode::Evaluate;
            } else if (value == "deviations") {
                o.mode = RunnerMode::Deviations;
            } else {
                return bad("expected learn, pilot, evaluate or deviations");
            }
        } else if (arg == "--learn") {
            o.learn_path = std::string(value);
        } else if (arg == "--episodes") {
            std::int64_t episodes = 0;
            if (!parseNumber(value, episodes) || episodes < 1 || episodes > kMaxEpisodes) {
                return bad("expected 1.." + std::to_string(kMaxEpisodes));
            }
            o.episodes = episodes;
        } else if (arg == "--threads") {
            unsigned threads = 0;
            if (!parseNumber(value, threads) || threads < 1 || threads > kMaxThreads) {
                return bad("expected 1.." + std::to_string(kMaxThreads));
            }
            o.threads = threads;
        } else if (arg == "--learning-seats") {
            std::vector<std::size_t> seats;
            if (!parseList(value, seats)) {
                return bad("expected seat indices such as 4,5");
            }
            o.learning_seats = std::move(seats);
        } else if (arg == "--eta") {
            double eta = 0.0;
            if (!parseDouble(value, eta)) {
                return bad("expected a number");
            }
            o.eta = eta;
        } else if (arg == "--mixes") {
            o.mixes_path = std::string(value);
        } else if (arg == "--episodes-file") {
            o.episodes_path = std::string(value);
        } else if (arg == "--source") {
            if (value == "frozen") {
                o.source = DeviationSource::Frozen;
            } else if (value == "joint") {
                o.source = DeviationSource::Joint;
            } else {
                return bad("expected frozen or joint");
            }
        } else if (arg == "--swap") {
            SeatSwap swap;
            if (!parseSwap(value, swap)) {
                return bad("expected <seat>:<half_spread> such as 4:2");
            }
            o.swap = swap;
        } else if (arg == "--expect-config-hash") {
            o.expect_config_hash = std::string(value);
        } else {  // --expect-learn-hash
            o.expect_learn_hash = std::string(value);
        }
    }

    if (o.mode) {
        const std::string problem = checkFlags(o, given);
        return problem.empty() ? result : fail(problem);
    }
    if (o.seed && o.seeds) {
        return fail("--seed and --seeds cannot be used together");
    }
    if (!o.out_dir) {
        const char* orphan = o.seed    ? "--seed"
                             : o.seeds ? "--seeds"
                             : o.steps ? "--steps"
                             : o.log   ? "--log"
                                       : nullptr;
        if (orphan != nullptr) {
            return fail(std::string(orphan) + " requires --out");
        }
    } else if (!o.config_path) {
        return fail("--out requires --config");
    }
    if (const std::string problem = checkFlags(o, given); !problem.empty()) {
        return fail(problem);
    }
    return result;
}

std::string usageText() {
    return "Usage: runner [options]\n"
           "\n"
           "Options:\n"
           "  -h, --help          Show this help and exit.\n"
           "  --version           Print the version and exit.\n"
           "  --config <path>     Load and validate a config file; print the resolved config as\n"
           "                      canonical JSON (without --out).\n"
           "\n"
           "Run mode (selected by --out; needs --config):\n"
           "  --out <dir>         Output directory; created if missing, must be empty if it exists.\n"
           "                      Writes <dir>/seed_<n>/run_meta.json for every seed, plus market.csv,\n"
           "                      agents.csv, trades.csv and parents.csv (--log full; --log summary\n"
           "                      has no per-step files and no parents.csv). Both modes write\n"
           "                      <dir>/summary.csv, one row per account per seed:\n"
           "                      seed,agent,final_inventory,final_cash,final_pnl_mid,\n"
           "                      final_pnl_fund,max_drawdown_fund,mean_sq_inventory,volume,fills,\n"
           "                      steps,status,edge_fund,inventory_fund. The last two: the edge,\n"
           "                      sum of s*q*(V_t-p) over the account's trades, and the inventory\n"
           "                      term, sum of q_{t-1}*(V_t-V_{t-1}); together final_pnl_fund.\n"
           "                      parents.csv has one row per closed institutional TWAP parent:\n"
           "                      agent,start_step,end_step,side,parent_qty,filled_qty,\n"
           "                      filled_notional,arrival_reference,unfilled_qty (the quantity\n"
           "                      shortfall, parent_qty - filled_qty). A parent still open when\n"
           "                      the run stops has no row.\n"
           "  --seed <n>          Run this seed instead of run.seed in the config.\n"
           "  --seeds <a>..<b>    Run every seed from a to b, inclusive (at most 100000).\n"
           "                      Not together with --seed.\n"
           "  --steps <n>         Replace run.steps. The config file's own value must still be\n"
           "                      valid; the result is validated again.\n"
           "  --log full|summary  Per-step CSV files (default) or only summary.csv.\n"
           "\n"
           "4c modes (ADR-011), selected by --mode. Each needs --config and --out, and <dir>\n"
           "must not exist. Seeds are checked against configs/seeds.json.\n"
           "  --mode learn --learn <learn.json> --episodes <E>\n"
           "                      [--threads <n>] [--plumbing]\n"
           "                      Writes episodes.jsonl, clip.json, final.json, run_meta.json;\n"
           "                      with --plumbing only plumbing.json and run_meta.json.\n"
           "  --mode pilot --learning-seats <i,j,..> --eta <x> --seeds <a>..<b>\n"
           "                      [--threads <n>]\n"
           "                      Writes pilot.json and run_meta.json.\n"
           "  --mode evaluate --mixes <final.json> --seeds <a>..<b>\n"
           "                      [--threads <n>] [--log full|summary] [--plumbing]\n"
           "                      [--swap <seat>:<half_spread>]\n"
           "                      Writes what run mode writes, and with --log full\n"
           "                      seed_<n>/quotes.csv (step,agent,bid,ask,inventory_before_act).\n"
           "                      --swap: after the draw, the learning seat <seat> becomes a\n"
           "                      fixed_spread_maker with that half-spread and the dealer's\n"
           "                      quote_qty; run_meta.json then has a swap object.\n"
           "  --mode deviations --source frozen|joint --seeds <a>..<b>\n"
           "                      --mixes <final.json> (frozen)\n"
           "                      --episodes-file <episodes.jsonl> (joint)\n"
           "                      [--threads <n>] [--plumbing]\n"
           "                      Writes deviations.jsonl and run_meta.json.\n"
           "  --expect-config-hash <hex>  Refuse another --config (every 4c mode).\n"
           "  --expect-learn-hash <hex>   Refuse another learn.json or input file (not pilot);\n"
           "                      required by evaluate and deviations without --plumbing.\n"
           "\n"
           "Exit codes: 0 all seeds finished; 2 usage, config, directory or write error (4c\n"
           "modes: also any refusal, a reproduce failure or a worker error);\n"
           "3 some seed halted with a ledger overflow (all files are still written);\n"
           "4 (4c modes) some run diverged: learn and pilot stop there, evaluate and\n"
           "deviations finish. Where several apply, 2 comes before 4 and 4 before 3.\n";
}

}  // namespace equilibrium::runner
