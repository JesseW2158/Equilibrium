#pragma once
// Fixture: equilibrium::Rng may hold std::mt19937_64 (ADR-004), and no other engine.
// Not compiled.

inline void f() {
    std::mt19937 other;
}
