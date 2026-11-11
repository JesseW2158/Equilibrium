# ADR-004: RNG streams and determinism

**Status:** Proposed (Phase 0)
**Date:** 2026-11-11
**Spec:** sections 2 (C13), 4.3, 4.8

## Context

Three later results depend on randomness behaving in a controlled way:

- The seat-swap evaluation (ADR-006) compares two agents on the same seed. That comparison is only paired if the market they face is driven by the same random numbers.
- The regret learner (ADR-005) re-runs an episode with one seat's strategy changed. The counterfactual payoffs are only meaningful if everything else is driven by the same random numbers.
- Results must be reproducible from a logged seed.

The standard library distributions (`std::normal_distribution` and the rest) are implementation-defined, so MSVC and libstdc++ produce different numbers from the same engine. `std::shuffle` is implementation-defined too.

## Decision

**Engine.** `std::mt19937_64`. Its output sequence for a given 64-bit seed is fixed by the C++ standard, and the standard fixes its 10000th output from the default seed, which gives a cheap conformance test.

**Samplers are ours.** `uniform01` (top 53 bits scaled to [0, 1)), unbiased `uniformInt(n)` by rejection, `bernoulli`, `normal` by Box-Muller using exactly two uniforms per draw and caching nothing, `exponential` by inversion, `lognormal`, `poisson` by Knuth's multiplication method, and Fisher-Yates `shuffle`. Each is a few lines and testable. Each consumes a fixed number of uniforms per call except `uniformInt` (rejection) and `poisson` (on average `lambda + 1`).

**Streams.** One master seed per run. Each component gets its own generator seeded by `deriveSeed(master, stream, index)`, a SplitMix64 mix of the three values. Streams: fundamental (GBM shocks and regime switches), noise, informed (one per trader, by index), institutional, ordering (the engine's per-step shuffles), learner (one per learning seat). Nothing draws from another component's stream.

**Common random numbers.** A component draws the same variates per event whatever the market state, then uses only the ones it needs (ADR-002: a noise market order still draws an offset and a lifetime). Two runs that differ only in who sits in the maker seats therefore see the same fundamental path and the same noise *intentions*; only the prices noise is posted at differ, because those depend on the book. The fundamental path being identical across seat assignments is a test, not an assumption.

**What is promised.**

- Same binary, same platform, same seed: identical output. Tested.
- Same seed on different platforms: *not* bit-identical. `exp`, `log`, `cos` and `sqrt` in different C libraries can differ in the last bit, and a one-ulp difference in a price-relevant quantity can change a rounding and from there the whole path. Statistical results must agree across platforms; exact paths need not. The browser build (Emscripten) is one more platform under the same rule.

## Consequences

- Seat swap and counterfactual replay compare like with like, which cuts the variance of paired differences sharply.
- Adding a draw inside one component changes only that component's sequence.
- Golden-value tests are per platform. A test that hard-codes a sampler output must hard-code only `mt19937_64` raw outputs or values computed without libm (`uniform01`, `uniformInt`, `shuffle`), which are portable.

## Alternatives considered

- **`std::` distributions:** not reproducible across standard libraries.
- **One shared generator:** any change in one component's draw count perturbs every other component, and seat swaps stop being paired.
- **A counter-based generator (Philox, PCG with streams):** stream splitting is cleaner, but it is a dependency or a hand-rolled implementation to verify. `mt19937_64` plus SplitMix64 seeding is standard and easy to defend.
- **`std::seed_seq` for stream seeds:** fully specified, but harder to explain than SplitMix64 and with no benefit here.
