// Fixture: outside agents/ the agents rules do not apply. Not compiled.

#include <array>
#include "equilibrium/engine.hpp"
#include "helper.hpp"

inline void f() {
    auto a = forStream(Stream::Noise);
}
