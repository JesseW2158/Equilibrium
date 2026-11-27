#include "cli.hpp"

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
        const bool takes_value = arg == "--config" || arg == "--out" || arg == "--seed" ||
                                 arg == "--seeds" || arg == "--steps" || arg == "--log";
        if (!takes_value) {
            return fail("unknown argument: " + std::string(arg));
        }
        const std::string flag(arg);
        const bool seen = (arg == "--config" && o.config_path) || (arg == "--out" && o.out_dir) ||
                          (arg == "--seed" && o.seed) || (arg == "--seeds" && o.seeds) ||
                          (arg == "--steps" && o.steps) || (arg == "--log" && o.log);
        if (seen) {
            return fail(flag + " given more than once");
        }
        if (i + 1 >= args.size()) {
            return fail(flag + (arg == "--config" ? " requires a path" : " requires a value"));
        }
        const std::string_view value = args[++i];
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
        } else {  // --log
            if (value == "full") {
                o.log = LogMode::Full;
            } else if (value == "summary") {
                o.log = LogMode::Summary;
            } else {
                return fail("--log: expected full or summary, got '" + std::string(value) + "'");
            }
        }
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
           "Exit codes: 0 all seeds finished; 2 usage, config, directory or write error;\n"
           "3 some seed halted with a ledger overflow (all files are still written).\n";
}

}  // namespace equilibrium::runner
