#pragma once
// dealer_tools: measurement of the public tape of a --log full run (ADR-010 s4, s6).
//
//   dealer_tools measure --run-dir <seed dir> --seed <s>
//                        [--h 10] [--w 10] [--burn-in-from 501] [--volume-memory 1000]
//
// Reads <seed dir>/market.csv (the pre_arrival_ref column is required), trades.csv and
// run_meta.json, rebuilds the public tape, runs the real core estimators over it with the
// dealer's timing, and writes ONE line of JSON with sufficient statistics (so that Python
// can pool them over seeds) to `out`. It runs no simulation. Exit codes: 0 done, 2 usage,
// file, format or seed-range error (nothing is written to `out`; the reason goes to `err`),
// or a failed write to `out`.
//
// Only a completed --log full run is measured: run_meta.json must say status "running", log
// "full" and steps_completed = steps_requested; market.csv must have that many steps and
// trades.csv stats.trades rows, as many in each step as market.csv's trades column, with seq
// 1, 2, 3, ... and price and qty within the core's bounds.
//
// Seeds 50,000-59,999 and >= 1,000,000 are refused. Python decides the finer windows.
// Outside --gate, a run dir with a competitive_dealer seat in run_meta.json's config.seats is
// refused unless --plumbing is given and the seed is in 1,900-1,999. The "dealers" array must
// have one entry per such seat (absent or empty without one).
// Gate path: `--gate --expect-config-hash HEX` accepts only seeds 51,000-51,199 (both flags are
// required together, and --plumbing is refused with them; a seed in that range without --gate
// is refused) and exits 2 if run_meta.json's config_hash differs from HEX. Seeds >= 1,000,000
// are refused even then.
//
// JSON keys (T = the number of steps in market.csv, ref[t] = pre_arrival_ref of step t):
//   seed, config_hash (both of run_meta.json), steps (T), h, w, burn_in_from, volume_memory
//   ols:   n, sx, sy, sxx, sxy, syy   for y = ref[t+h] - ref[t], x = OFI_w(t), over every t
//          with 1 <= t and t + h <= T. OFI_w(t) uses trades of steps t-w .. t-1 only.
//   sigma: n, sum_sq   over the first differences ref[t] - ref[t-1], t = 2..T
//   a:     obs_count, sum_value_shares, sum_shares, burnin_sum_value_shares,
//          burnin_sum_shares   over every markout observation with t + h <= T (the A-NULL
//          statistic is burnin_sum_value_shares / burnin_sum_shares); the burn-in sums
//          cover steps >= burn_in_from. Estimator prior 0.
//   a_dealer_timing: the same five sums with t + h <= T - 1. The dealer's last act is in
//          step T and feeds step T - 1, so its own raw_markout_mean_after_burnin is the
//          ratio of these two burn-in sums (the DL-ANULL-TIE check), not of the full ones.
//   ofi_consistent, volatility_consistent, adverse_selection_consistent
//          (the estimators' consistent() after the run; the last one is for the full feed)

#include <iosfwd>
#include <span>
#include <string_view>

namespace equilibrium::dealer_tools {

// `args` excludes the program name. Returns the exit code.
int run(std::span<const std::string_view> args, std::ostream& out, std::ostream& err);

}  // namespace equilibrium::dealer_tools
