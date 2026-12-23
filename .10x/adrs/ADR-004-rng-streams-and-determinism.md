# ADR-004: RNG streams and determinism

**Status:** Accepted (Phase 0, advisor review 2026-11-12)
**Date:** 2026-11-11, revised 2026-11-12 after advisor review
**Spec:** sections 2 (C13), 4.3, 4.8

## Context

Three later results depend on randomness behaving in a controlled way:

- The seat-swap evaluation (ADR-006) compares two agents on the same seed. That comparison is only paired if the market they face is driven by the same random numbers.
- The regret learner (ADR-005) re-runs an episode with one seat's strategy changed. The counterfactual payoffs are only meaningful if everything else is driven by the same random numbers.
- Results must be reproducible from a logged seed.

The standard library distributions (`std::normal_distribution` and the rest) are implementation-defined, so MSVC and libstdc++ produce different numbers from the same engine. `std::shuffle` is implementation-defined too.

## Decision

**Engine.** `std::mt19937_64`. Its output sequence for a given 64-bit seed is fixed by the C++ standard, and the standard fixes its 10000th output from the default seed, which gives a cheap conformance test.

**Samplers are ours.** `uniform01` (top 53 bits scaled to [0, 1)), unbiased `uniformInt(n)` by rejection, `bernoulli`, `normal` by Box-Muller using exactly two uniforms per draw and caching nothing, `exponential` by inversion, `lognormal`, `poisson` by Knuth's multiplication method, `categorical` (for sampling a learner's mixed strategy), and Fisher-Yates `shuffle`. Each is a few lines and testable. Each consumes a fixed number of uniforms per call except `uniformInt` (rejection) and `poisson` (on average `lambda + 1`).

**Streams.** One master seed per run. Each component gets its own generator seeded by `deriveSeed(master, stream, index)`. Streams:

- fundamental (GBM shocks and regime switches);
- noise;
- informed (indexed by **seat index**, the 0-based position in the run's seat list, not by a count of informed traders; the Phase 3 informed trader is deterministic and does not open it);
- institutional (indexed by seat index);
- maker order (the engine's per-step shuffle of maker seats);
- arrival order (the engine's per-step shuffle of the arrival slot list, ADR-003);
- learner (one per learning seat, seeded from the learning run's own seed because it spans episodes, ADR-005).

Every per-seat stream is keyed by seat index, so putting a different agent in a seat never shifts another seat's draws (advisor item 11). Nothing draws from another component's stream. `Rng` is move-only, so a stream cannot be duplicated by an accidental copy.

The seed derivation is pinned, so golden tests can check it on every platform:

```
G      = 0x9E3779B97F4A7C15
mix(z) = SplitMix64 finaliser: z ^= z >> 30; z *= 0xBF58476D1CE4E5B9;
                               z ^= z >> 27; z *= 0x94D049BB133111EB; z ^= z >> 31
h = mix(master + G); h = mix(h + G + stream); h = mix(h + G + index)   (mod 2^64)
```

Inputs are chained through `mix`, never xor-ed or summed raw, so structured inputs (consecutive master seeds, small stream numbers) do not cancel. `mix` is a bijection: seeds are guaranteed distinct when only one of the three inputs differs. Any other collision has probability about 2^-64.

**Common random numbers.** Every random draw is decoupled from the book:

- Each component draws a fixed number of variates per event or per step, whatever the market state, then uses only the ones it needs. A noise market order still draws an offset and a lifetime (ADR-002). A noise order priced out of range is dropped after its draws.
- An agent that draws randomness draws a count fixed by its configuration and the step number alone, never by the book or its own fills, whether or not it trades. (The institutional trader draws one coin per parent order, at the parent's first step.)
- The engine's two shuffles act on lists whose length never depends on the book: maker seats, and the fixed arrival slot list (ADR-003). The arrival shuffle has its own stream for that reason. Sharing one stream with the maker shuffle would let one changed arrival desynchronise every later maker shuffle.

Two runs that differ only in who sits in the maker seats therefore see the same fundamental path, the same noise intentions and the same orderings. Only the prices that book-dependent orders are posted at differ. The fundamental path being identical across seat assignments is a test, not an assumption.

**What is promised.**

- Same binary, same platform, same seed: identical output. Tested.
- Same seed on different platforms: *not* bit-identical. `exp`, `log` and `cos` in different C libraries can differ in the last bit (`sqrt` cannot; IEEE 754 requires it correctly rounded), and a one-ulp difference in a price-relevant quantity can change a rounding and from there the whole path. Statistical results must agree across platforms; exact paths need not. The browser build (Emscripten) is one more platform under the same rule.

## Consequences

- Seat swap and counterfactual replay compare like with like, which cuts the variance of paired differences sharply.
- Adding a draw inside one component changes only that component's sequence.
- Golden-value tests are per platform. A test that hard-codes a sampler output must hard-code only `mt19937_64` raw outputs, `deriveSeed`, or values computed without libm (`uniform01`, `uniformInt`, `bernoulli`, `categorical`, `shuffle`), which are portable.
- Hard rule 5 (no `std::*_distribution`, no `std::shuffle`, no `std::random_device`, no clock-based seeding) is enforced by the core dependency guard, not only by review.

## Alternatives considered

- **`std::` distributions:** not reproducible across standard libraries.
- **One shared generator:** any change in one component's draw count perturbs every other component, and seat swaps stop being paired.
- **A counter-based generator (Philox, PCG with streams):** stream splitting is cleaner, but it is a dependency or a hand-rolled implementation to verify. `mt19937_64` plus SplitMix64 seeding is standard and easy to defend.
- **`std::seed_seq` for stream seeds:** fully specified, but harder to explain than SplitMix64 and with no benefit here.

## Amendment, 2026-11-25 (Phase 3 header review)

**Change.** (1) The informed and institutional streams are keyed by seat index, not by a per-type trader count. (2) "Draws the same count every step" now reads "draws a count fixed by its configuration and the step number alone".

**Why.** (1) A seat swap that changes which seat holds an informed trader would otherwise shift another seat's draws and break the pairing (advisor item 11). (2) The institutional trader draws one coin per parent order, on a schedule fixed by its config; drawing and discarding a coin every step would add nothing to the common-random-numbers property.

**Reviewed by** the advisor at the Phase 3 header review.

*Amended by ADR-011 (Phase 4c): new streams `FrozenProfile = 8` and `JointSample = 9` in `rng.hpp`.*
