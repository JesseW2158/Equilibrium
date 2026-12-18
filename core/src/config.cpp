#include "equilibrium/config.hpp"

#include <charconv>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <string>
#include <variant>
#include <vector>

#include "equilibrium/rng.hpp"
#include "equilibrium/types.hpp"

namespace equilibrium {

namespace {

std::string fmt(double v) {
    if (std::isnan(v)) {
        return "NaN";
    }
    if (std::isinf(v)) {
        return v > 0 ? "infinity" : "-infinity";
    }
    char buf[64];
    const auto result = std::to_chars(buf, buf + sizeof buf, v);
    return std::string(buf, result.ptr);
}

std::string fmt(std::int64_t v) {
    char buf[32];
    const auto result = std::to_chars(buf, buf + sizeof buf, v);
    return std::string(buf, result.ptr);
}

// Checks lo <= v <= hi (each end inclusive or exclusive). NaN and infinity fail.
// Returns true if the value is acceptable; otherwise records an error.
bool checkRange(std::vector<ConfigError>& errors, const char* path, double v, double lo,
                bool lo_inclusive, double hi, bool hi_inclusive) {
    const bool above_lo = lo_inclusive ? v >= lo : v > lo;
    const bool below_hi = hi_inclusive ? v <= hi : v < hi;
    if (std::isfinite(v) && above_lo && below_hi) {
        return true;
    }
    errors.push_back({path, "must be a finite number in " + std::string(lo_inclusive ? "[" : "(") +
                                fmt(lo) + ", " + fmt(hi) + (hi_inclusive ? "]" : ")") +
                                ", got " + fmt(v)});
    return false;
}

bool checkRange(std::vector<ConfigError>& errors, const char* path, std::int64_t v,
                std::int64_t lo, std::int64_t hi) {
    if (v >= lo && v <= hi) {
        return true;
    }
    errors.push_back({path, "must be an integer in [" + fmt(lo) + ", " + fmt(hi) + "], got " +
                                fmt(v)});
    return false;
}

// Which values of one seat passed their own range check; a seat's cross-field rules
// run only on values that did.
struct SeatChecks {
    bool first_ok = false;   // informed: entry_threshold_ticks; institutional: duration_steps
    bool second_ok = false;  // informed: exit_threshold_ticks;  institutional: slices
    bool third_ok = false;   // informed: lag_steps
};

// Range checks for one seat; `path` is "seats[i]". Overloaded per alternative.
struct SeatChecker {
    std::vector<ConfigError>& errors;
    std::string path;

    SeatChecks operator()(const FixedSpreadMakerConfig& s) const {
        checkRange(errors, (path + ".half_spread_ticks").c_str(), s.half_spread_ticks, 1, 10'000);
        checkRange(errors, (path + ".quote_qty").c_str(), s.quote_qty, kMinOrderQty,
                   kMaxOrderQty);
        return {};
    }

    SeatChecks operator()(const InformedTraderConfig& s) const {
        SeatChecks ok;
        ok.first_ok = checkRange(errors, (path + ".entry_threshold_ticks").c_str(),
                                 s.entry_threshold_ticks, 0.0, false, 10'000.0, true);
        // exit < entry is cross-field; on its own it must be finite and in [0, 10'000].
        ok.second_ok = checkRange(errors, (path + ".exit_threshold_ticks").c_str(),
                                  s.exit_threshold_ticks, 0.0, true, 10'000.0, true);
        checkRange(errors, (path + ".inventory_cap").c_str(), s.inventory_cap, 1, 1'000'000);
        checkRange(errors, (path + ".order_qty").c_str(), s.order_qty, kMinOrderQty,
                   kMaxOrderQty);
        ok.third_ok =
            checkRange(errors, (path + ".lag_steps").c_str(), s.lag_steps, 0, kMaxLagSteps);
        checkRange(errors, (path + ".max_participation").c_str(), s.max_participation, 0.0, false,
                   1.0, true);
        return ok;
    }

    SeatChecks operator()(const InstitutionalTraderConfig& s) const {
        SeatChecks ok;
        checkRange(errors, (path + ".parent_qty").c_str(), s.parent_qty, kMinOrderQty,
                   kMaxOrderQty);
        constexpr std::int64_t kMaxDuration = 100'000;
        ok.first_ok =
            checkRange(errors, (path + ".duration_steps").c_str(), s.duration_steps, 1,
                       kMaxDuration);
        // slices is in [1, duration_steps]; with a bad duration, the widest possible range.
        ok.second_ok = checkRange(errors, (path + ".slices").c_str(), s.slices, 1,
                                  ok.first_ok ? s.duration_steps : kMaxDuration);
        checkRange(errors, (path + ".gap_steps").c_str(), s.gap_steps, 0, 1'000'000);
        checkRange(errors, (path + ".limit_offset_ticks").c_str(), s.limit_offset_ticks, 0.0, true,
                   1000.0, true);
        return ok;
    }

    // Declaration order of CompetitiveDealerConfig (ADR-010 s7).
    SeatChecks operator()(const CompetitiveDealerConfig& s) const {
        checkRange(errors, (path + ".quote_qty").c_str(), s.quote_qty, kMinOrderQty,
                   kMaxOrderQty);
        const auto raw = static_cast<std::int64_t>(s.placement);
        checkRange(errors, (path + ".placement").c_str(), raw,
                   static_cast<std::int64_t>(Placement::Improve),
                   static_cast<std::int64_t>(Placement::Behind));
        checkRange(errors, (path + ".skew_multiplier").c_str(), s.skew_multiplier, 0.0, true,
                   100.0, true);
        checkRange(errors, (path + ".floor_multiplier").c_str(), s.floor_multiplier, 0.0, true,
                   100.0, true);
        checkRange(errors, (path + ".gamma").c_str(), s.gamma, 0.0, true, 1e6, true);
        checkRange(errors, (path + ".beta_ticks").c_str(), s.beta_ticks, -1e4, true, 1e4, true);
        checkRange(errors, (path + ".horizon_steps").c_str(), s.horizon_steps, 1, kMaxLagSteps);
        checkRange(errors, (path + ".ofi_window_steps").c_str(), s.ofi_window_steps, 1,
                   kMaxLagSteps);
        checkRange(errors, (path + ".sigma_prior_ticks").c_str(), s.sigma_prior_ticks, 0.0, false,
                   1e4, true);
        checkRange(errors, (path + ".sigma_half_life_steps").c_str(), s.sigma_half_life_steps, 1.0,
                   true, 1e6, true);
        checkRange(errors, (path + ".a_prior_ticks").c_str(), s.a_prior_ticks, -1e4, true, 1e4,
                   true);
        checkRange(errors, (path + ".a_volume_memory_shares").c_str(), s.a_volume_memory_shares,
                   1.0, true, 1e9, true);
        checkRange(errors, (path + ".default_markup_ticks").c_str(), s.default_markup_ticks, 0.0,
                   true, 1e4, true);
        checkRange(errors, (path + ".inventory_limit_shares").c_str(), s.inventory_limit_shares, 1,
                   1'000'000'000);
        return {};
    }
};

}  // namespace

std::vector<ConfigError> validate(const Config& config) {
    std::vector<ConfigError> errors;

    // run
    // seed: any value allowed.
    const bool steps_ok = checkRange(errors, "run.steps", config.run.steps, 1, 1'000'000);

    // market
    const MarketConfig& m = config.market;
    checkRange(errors, "market.opening_price_ticks", m.opening_price_ticks, 100, 1'000'000);
    const bool drift_ok =
        checkRange(errors, "market.drift_per_step", m.drift_per_step, -0.01, true, 0.01, true);
    const bool quiet_ok =
        checkRange(errors, "market.sigma_quiet", m.sigma_quiet, 0.0, false, 0.1, true);
    const bool stressed_ok =
        checkRange(errors, "market.sigma_stressed", m.sigma_stressed, 0.0, false, 0.1, true);
    checkRange(errors, "market.p_quiet_to_stressed", m.p_quiet_to_stressed, 0.0, true, 1.0, true);
    checkRange(errors, "market.p_stressed_to_quiet", m.p_stressed_to_quiet, 0.0, true, 1.0, true);

    // noise
    const NoiseConfig& n = config.noise;
    checkRange(errors, "noise.arrival_rate", n.arrival_rate, 0.0, true, Rng::kMaxPoissonLambda,
               true);
    checkRange(errors, "noise.p_market", n.p_market, 0.0, true, 1.0, true);
    checkRange(errors, "noise.offset_mean_ticks", n.offset_mean_ticks, 0.0, false, 1000.0, true);
    checkRange(errors, "noise.size_log_mu", n.size_log_mu, -10.0, true, 7.0, true);
    checkRange(errors, "noise.size_log_sigma", n.size_log_sigma, 0.0, true, 2.0, true);
    checkRange(errors, "noise.max_order_qty", n.max_order_qty, 1, 100'000);
    checkRange(errors, "noise.lifetime_mean_steps", n.lifetime_mean_steps, 1.0, true, 1'000'000.0,
               true);

    // seats
    if (config.seats.size() > kMaxSeats) {
        errors.push_back({"seats", "at most " + std::to_string(kMaxSeats) +
                                       " seats are allowed, got " +
                                       std::to_string(config.seats.size())});
    }
    std::vector<SeatChecks> seat_ok;
    seat_ok.reserve(config.seats.size());
    for (std::size_t i = 0; i < config.seats.size(); ++i) {
        // One overload per alternative: a new SeatConfig alternative without its
        // checks here does not compile.
        seat_ok.push_back(
            std::visit(SeatChecker{errors, "seats[" + std::to_string(i) + "]"}, config.seats[i]));
    }

    // Cross-field rules. Each runs only when every value it uses passed its own
    // range check, so a bad value is reported once, not again as a confusing
    // derived error (and NaN never reaches a comparison).
    if (quiet_ok && stressed_ok && !(m.sigma_stressed >= m.sigma_quiet)) {
        errors.push_back({"market.sigma_stressed",
                          "must be >= market.sigma_quiet (" + fmt(m.sigma_quiet) + "), got " +
                              fmt(m.sigma_stressed)});
    }
    // Informed seats: exit < entry, and lag_steps <= run.steps.
    for (std::size_t i = 0; i < config.seats.size(); ++i) {
        const auto* seat = std::get_if<InformedTraderConfig>(&config.seats[i]);
        if (seat == nullptr) {
            continue;
        }
        const std::string path = "seats[" + std::to_string(i) + "]";
        if (seat_ok[i].first_ok && seat_ok[i].second_ok &&
            !(seat->exit_threshold_ticks < seat->entry_threshold_ticks)) {
            errors.push_back({path + ".exit_threshold_ticks",
                              "must be < entry_threshold_ticks (" + fmt(seat->entry_threshold_ticks) +
                                  "), got " + fmt(seat->exit_threshold_ticks)});
        }
        if (seat_ok[i].third_ok && steps_ok && seat->lag_steps > config.run.steps) {
            errors.push_back({path + ".lag_steps", "must be <= run.steps (" +
                                                       fmt(config.run.steps) + "), got " +
                                                       fmt(seat->lag_steps)});
        }
    }
    // Institutional seats: duration_steps is a multiple of slices (equal TWAP gaps).
    for (std::size_t i = 0; i < config.seats.size(); ++i) {
        const auto* seat = std::get_if<InstitutionalTraderConfig>(&config.seats[i]);
        if (seat != nullptr && seat_ok[i].first_ok && seat_ok[i].second_ok &&
            seat->duration_steps % seat->slices != 0) {
            errors.push_back({"seats[" + std::to_string(i) + "].slices",
                              "duration_steps (" + fmt(seat->duration_steps) +
                                  ") must be a multiple of slices, got " + fmt(seat->slices)});
        }
    }
    if (stressed_ok && drift_ok && steps_ok) {
        const double steps = static_cast<double>(config.run.steps);
        const double span = 4.0 * m.sigma_stressed * std::sqrt(steps) +
                            std::fabs(m.drift_per_step) * steps;
        const double limit = std::log(10.0);
        if (!(span <= limit)) {
            errors.push_back(
                {"market.sigma_stressed",
                 "4 * sigma_stressed * sqrt(run.steps) + |drift_per_step| * run.steps must be <= "
                 "ln(10) = " +
                     fmt(limit) + ", got " + fmt(span) +
                     " (a four-sigma path could move the fundamental value by more than a "
                     "factor of ten)"});
        }
    }

    return errors;
}

}  // namespace equilibrium
