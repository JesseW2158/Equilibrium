#pragma once
// dealer_tools shadow: the distinctness tool for the 4c grid (ADR-010 s4).
//
//   dealer_tools shadow --config <fixed-field config.json> --dealer-params <dealer.json>
//                       --seeds A..B --steps N --out <file.jsonl> --focal-seat K
//
// Runs the real simulation of the config (no competitive_dealer seat; seat K, 0-based, is a
// fixed_spread_maker). The seats come from makeSeats through the engine's SeatFactory and
// seat K is wrapped in a decorator that forwards act() and onFill() unchanged to the real
// FixedSpreadMaker, so the run is byte-identical to a plain one. Inside the same act() the
// decorator feeds one shadow QuotePolicy with that BookView (its estimators use only public
// data), builds the 24 strategies (placement {improve, join, behind} x s {1, 4} x f
// {1, 2, 4, 8}) at q in {-5, 0, +5} lots with the real QuoteBuilder, and counts, for each
// of the 276 pairs (i < j, lexicographic in (i, j)), the acts at which the two quotes
// differ (a side present in one and not the other, or a different price on a side).
//
// --dealer-params is one CompetitiveDealerConfig object in the seat format of the config
// ("type" optional). Only seeds 1,200-1,299 and 1,900-1,999 are accepted. One JSON line per
// seed goes to --out:
//   {"seed":S,"config_hash":"...","steps":T,"acts":A,"strategies":[{"placement":..,"s":..,
//    "f":..} x 24],"q_lots":[-5,0,5],"differ":[[276],[276],[276]],"estimators_consistent":b}
// Exit codes: 0 done, 2 usage, file, config, seed-range or refusal error (nothing is
// written), 3 a ledger overflow in some seed.

#include <array>
#include <cstddef>
#include <cstdint>
#include <iosfwd>
#include <memory>
#include <span>
#include <string>
#include <string_view>
#include <vector>

#include "equilibrium/agent.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/dealer/quote_builder.hpp"
#include "equilibrium/dealer/quote_params.hpp"
#include "equilibrium/dealer/quote_policy.hpp"
#include "equilibrium/engine.hpp"
#include "equilibrium/step_sink.hpp"

namespace equilibrium::dealer_tools {

inline constexpr std::size_t kShadowStrategies = 24;
inline constexpr std::size_t kShadowPairs = 276;  // 24 * 23 / 2
inline constexpr std::size_t kShadowQCount = 3;
inline constexpr std::array<std::int64_t, kShadowQCount> kShadowQLots{-5, 0, 5};

struct ShadowStrategy {
    Placement placement = Placement::Join;
    int s = 1;
    int f = 1;
};

// The 24 strategies in the order placement (improve, join, behind) x s (1, 4) x f (1, 2, 4, 8).
[[nodiscard]] const std::array<ShadowStrategy, kShadowStrategies>& shadowStrategies() noexcept;

// The index of the pair (i, j), i < j < 24, in lexicographic order of (i, j): 0 .. 275.
[[nodiscard]] std::size_t shadowPairIndex(std::size_t i, std::size_t j) noexcept;

// True if the quotes differ: a side present in one and not in the other, or a different
// price on a side present in both. Quantities are not compared.
[[nodiscard]] bool shadowQuotesDiffer(const Quote& a, const Quote& b) noexcept;

using ShadowCounts = std::array<std::array<std::int64_t, kShadowPairs>, kShadowQCount>;

// One shadow QuotePolicy and the pairwise difference counts.
class ShadowEvaluator {
public:
    ShadowEvaluator(const CompetitiveDealerConfig& dealer, double opening_price);

    // One act: feeds the policy with `view` (inventory 0), then accumulate()s its inputs.
    void observe(const BookView& view);
    // Builds the 24 quotes at each q from `base` (inventory overridden to q_lots * quote_qty)
    // and counts the differing pairs. Counts one act.
    void accumulate(const QuoteInputs& base);

    [[nodiscard]] std::int64_t acts() const noexcept { return acts_; }
    [[nodiscard]] const ShadowCounts& differ() const noexcept { return differ_; }
    [[nodiscard]] bool estimatorsConsistent() const noexcept { return policy_.consistent(); }

private:
    QuotePolicy policy_;
    QuoteBuilder builder_;
    Qty quote_qty_;
    std::int64_t acts_ = 0;
    ShadowCounts differ_{};
};

// Forwards act(), onFill() and drainParentRecords() unchanged to `inner`; in act() it also
// calls evaluator.observe(view) (after inner's act, which it does not touch).
class ShadowMaker final : public Agent {
public:
    ShadowMaker(std::unique_ptr<Agent> inner, ShadowEvaluator& evaluator);

    [[nodiscard]] AgentAction act(const BookView& view) override;
    void onFill(const Fill& fill) override;
    void drainParentRecords(std::vector<ParentRecord>& out) override;

private:
    std::unique_ptr<Agent> inner_;
    ShadowEvaluator* evaluator_;
};

struct ShadowSeedResult {
    std::uint64_t seed = 0;
    std::string config_hash;
    std::int64_t steps = 0;
    EngineStatus status = EngineStatus::Running;
    std::int64_t acts = 0;
    ShadowCounts differ{};
    bool estimators_consistent = true;
};

// Runs config.run.steps steps of `config` (its seed as it stands) with seat `focal` wrapped.
// No seed guard (the CLI has it; tests call this directly). Preconditions: validate(config)
// is empty, config has no competitive_dealer seat, seat `focal` is a fixed_spread_maker.
// `sink` may be null.
[[nodiscard]] ShadowSeedResult runShadowSeed(const Config& config,
                                             const CompetitiveDealerConfig& dealer,
                                             std::size_t focal, StepSink* sink = nullptr);

// The one-line JSON of a result, with a trailing newline.
[[nodiscard]] std::string shadowJsonLine(const ShadowSeedResult& result);

// Parses a dealer-params document (one CompetitiveDealerConfig object). Returns "" and sets
// `out`, or the error text.
[[nodiscard]] std::string parseDealerParams(std::string_view text, CompetitiveDealerConfig& out);

// The "shadow" subcommand; `args` exclude "shadow". Returns the exit code.
int runShadowCommand(std::span<const std::string_view> args, std::ostream& out,
                     std::ostream& err);

}  // namespace equilibrium::dealer_tools
