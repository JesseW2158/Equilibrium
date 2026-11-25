#pragma once
// Fixture for the agents/ token rule (ADR-004). Not compiled.
// forStream in a comment is fine.

inline void f() {
    auto a = forStream(1);
    auto b = deriveSeed(1, 2);
    auto c = Stream::Noise;
    RunConfig d;
    auto e = run.seed;
    /* x */ auto g = forStream(2);
}
