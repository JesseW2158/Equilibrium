#pragma once
// Fixture: the one place a <random> engine may be named, equilibrium::Rng (ADR-004).
// Not compiled.

#include <random>

namespace equilibrium {
class Rng {
    std::mt19937_64 engine_;
};
}  // namespace equilibrium
