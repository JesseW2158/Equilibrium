#include "parallel.hpp"

#include <algorithm>
#include <atomic>
#include <exception>
#include <limits>
#include <mutex>
#include <thread>

namespace equilibrium::runner {

void parallelFor(std::size_t count, unsigned threads,
                 const std::function<void(std::size_t)>& fn) {
    std::atomic<std::size_t> next{0};
    std::atomic<bool> failed{false};
    std::mutex mutex;  // guards error and error_index
    std::exception_ptr error;
    std::size_t error_index = std::numeric_limits<std::size_t>::max();

    const auto work = [&] {
        while (!failed) {
            const std::size_t i = next++;
            if (i >= count) {
                return;
            }
            try {
                fn(i);
            } catch (...) {
                const std::lock_guard lock(mutex);
                if (i < error_index) {
                    error_index = i;
                    error = std::current_exception();
                }
                failed = true;
            }
        }
    };
    const std::size_t workers = std::min<std::size_t>(std::max(threads, 1U), count);
    {
        std::vector<std::jthread> pool;  // joined at the end of this block
        for (std::size_t w = 1; w < workers; ++w) {
            pool.emplace_back(work);
        }
        work();  // this thread is the first worker
    }
    if (error) {
        std::rethrow_exception(error);
    }
}

std::vector<RunOutcome> runAll(std::span<const Config> configs, unsigned threads) {
    std::vector<RunOutcome> outcomes(configs.size());
    parallelFor(configs.size(), threads,
                [&](std::size_t j) { outcomes[j] = runSummaries(configs[j]); });
    return outcomes;
}

}  // namespace equilibrium::runner
