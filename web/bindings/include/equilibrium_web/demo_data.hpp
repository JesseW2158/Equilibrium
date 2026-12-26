#pragma once
// The demo's markets: the frozen data file web/data/strategies.json, read into configs the
// core can run. See ADR-013 and spec 4.12.
//
// The data file is generated from the committed configs and learned mixes by
// web/scripts/build-data.mjs and never edited by hand. Each market is one the headline test
// evaluated (cells A to D), unchanged, with the frozen average mixes of its learning run.

#include <cstddef>
#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

#include "equilibrium/config.hpp"

namespace equilibrium::web {

// The demo's own seeds: outside the training range (1-99,999) and the test range
// (1,000,000 up), so no visitor's run is on a seed used for tuning, learning or a reported
// result (ADR-006, ADR-013). Every run the module makes is refused outside it.
inline constexpr std::uint64_t kFirstDemoSeed = 100'000;
inline constexpr std::uint64_t kLastDemoSeed = 999'999;

struct DemoMarket {
    std::string id;                           // "fixed-frequent", ...; unique in the file
    Config config;                            // as evaluated; run.seed is overwritten per run
    std::vector<std::size_t> learning_seats;  // indices into config.seats, increasing
    std::vector<std::vector<double>> mixes;   // one per learning seat, kNumStrategies each
    std::vector<double> volatilities;         // the levels offered; a subset of {0.5, 1, 2}
                                              // that contains 1 (the release check, ADR-013)

    bool operator==(const DemoMarket&) const = default;
};

struct DemoDataResult {
    std::vector<DemoMarket> markets;  // non-empty iff errors is empty
    std::vector<ConfigError> errors;
};

// Reads the data file. The "config" member of each market goes through io::parseConfig, so
// it has the same rules as a runner config. Errors: malformed JSON, a missing or unknown key,
// a wrong type, a repeated id, and anything that breaks a precondition of drawProfile or
// profileConfigs (frozen.hpp). The keys only the page uses (field, informed, caveats,
// off_base_volatility_caveats, sources) must be present and are not read further.
//
// Never throws, by construction and not by a catch: Emscripten builds have catching off, so a
// throw would abort the module. No .at(), no unchecked get<T>(); parsing with
// allow_exceptions = false; dumping with error_handler_t::replace. The same table of bad
// inputs runs natively and in the module under Node. The exception is depth: a "config" nested
// many thousands of levels deep exhausts the module's stack. Only our own data file gets there.
[[nodiscard]] DemoDataResult parseDemoData(std::string_view json_text);

// What the visitor asks for.
struct RunRequest {
    std::string market;       // a DemoMarket::id
    double volatility = 1.0;  // multiplies sigma_quiet and sigma_stressed; one of the market's
                              // volatilities. Nothing is refitted to it.
    std::uint64_t seed = kFirstDemoSeed;

    bool operator==(const RunRequest&) const = default;
};

struct ResolvedRun {
    std::optional<Config> config;     // engaged iff errors is empty; passes validate()
    std::vector<ConfigError> errors;  // unknown market, volatility not offered by the market,
                                      // seed outside the demo range
};

// The config one request runs: the market's config with the seed, the scaled volatility and,
// on each learning seat, the strategy drawProfile() draws for this seed. The draw is the one
// the evaluation used, so the live view and a batch run of the same request are the same run.
[[nodiscard]] ResolvedRun resolveRun(const std::vector<DemoMarket>& markets,
                                     const RunRequest& request);

}  // namespace equilibrium::web
