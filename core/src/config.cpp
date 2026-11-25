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

// Range checks for one seat; `path` is "seats[i]". Overloaded per alternative.
struct SeatChecker {
    std::vector<ConfigError>& errors;
    std::string path;

    void operator()(const FixedSpreadMakerConfig& s) const {
        checkRange(errors, (path + ".half_spread_ticks").c_str(), s.half_spread_ticks, 1, 10'000);
        checkRange(errors, (path + ".quote_qty").c_str(), s.quote_qty, kMinOrderQty,
                   kMaxOrderQty);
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
    for (std::size_t i = 0; i < config.seats.size(); ++i) {
        // One overload per alternative: a new SeatConfig alternative without its
        // checks here does not compile.
        std::visit(SeatChecker{errors, "seats[" + std::to_string(i) + "]"}, config.seats[i]);
    }

    // Cross-field rules. Each runs only when every value it uses passed its own
    // range check, so a bad value is reported once, not again as a confusing
    // derived error (and NaN never reaches a comparison).
    if (quiet_ok && stressed_ok && !(m.sigma_stressed >= m.sigma_quiet)) {
        errors.push_back({"market.sigma_stressed",
                          "must be >= market.sigma_quiet (" + fmt(m.sigma_quiet) + "), got " +
                              fmt(m.sigma_stressed)});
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
