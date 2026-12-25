#pragma once
// The one parallel map of the 4c modes (ADR-011 s8: threads in apps only). Results go to
// indexed slots, so nothing depends on the number of threads.

#include <cstddef>
#include <functional>
#include <span>
#include <vector>

#include "equilibrium/config.hpp"
#include "equilibrium/learn/run.hpp"

namespace equilibrium::runner {

// Calls fn(i) for every i in [0, count) on at most `threads` threads (0 counts as 1). Once a
// call has thrown no further index is started, and after all threads have finished the
// exception of the lowest index is rethrown.
void parallelFor(std::size_t count, unsigned threads,
                 const std::function<void(std::size_t)>& fn);

// runSummaries(configs[j]) in slot j.
[[nodiscard]] std::vector<RunOutcome> runAll(std::span<const Config> configs, unsigned threads);

}  // namespace equilibrium::runner
