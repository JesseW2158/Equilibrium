# ADR-013: Browser demo bindings (Phase 8a)

**Status:** Accepted (advisor review 1, 2026-12-26: 8 blocking items applied; demo seeds approved by the user)
**Date:** 2026-12-26
**Spec:** sections 4.12, 7 (Phase 8a); ADR-003, ADR-004, ADR-006, ADR-011, ADR-012

## Context

The demo runs the C++ core in a visitor's browser, watch-only. Phase 8a builds what the page needs from this repo: a snapshot, bindings, a typed worker wrapper, the frozen strategies as a data file, and a batch entry point. The page itself is 8b, in the portfolio repo.

## Decision

1. **Everything new lives in `web/`. No `core/` or `io/` header changes.** `web/bindings` is a C++ library (`equilibrium_web`: core, io, and nlohmann/json privately), built natively too, so its logic is tested by Catch2 on every compiler. Only `bindings.cpp` is Emscripten-only. The `wasm` preset stays core-only, because it proves that the core needs nothing else. A new option and preset, `web`, builds core, io and `web/bindings` only.
2. **JSON text across the boundary, five C functions,** each one member of `DemoApi`:

   ```c
   const char* eq_load(const char* data_json);
   const char* eq_start(const char* request_json);
   const char* eq_advance(int32_t steps);
   const char* eq_follow(uint32_t agent);
   const char* eq_run_market(const char* request_json);
   ```

   - A returned string belongs to the module and is valid until the next call to any of them. The caller allocates its input on the heap (`stringToNewUTF8`) and frees it: `ccall`'s own string type copies onto the 64 KB stack.
   - No 64-bit parameter, because those need a JavaScript BigInt.
   - The shipped data and the configs are JSON already and go through `io::parseConfig`, so the browser applies the runner's validation. A snapshot is a few kilobytes, at most 30 times a second.
   - Plain C exports, not embind, and `-sDYNAMIC_EXECUTION=0`: the site's Content-Security-Policy will allow `wasm-unsafe-eval` but not `unsafe-eval`. Also `-sALLOW_MEMORY_GROWTH=1`.
   - Exceptions are not caught under Emscripten, so the library must not throw by construction (`demo_data.hpp`). One table of bad inputs runs natively and in the module.
3. **Four markets, the populations of the headline's cells A to D, unchanged:** one adaptive maker with three fixed-spread makers, or four learned dealers, each with frequent or selective informed trading. The informed knob switches market, so each regime runs with the parameters and mixes fitted to it. The strategy of each learning seat is drawn once per seed by `drawProfile`, as in the evaluation.
   **The demo does not reproduce the headline comparison.** That swapped one seat between the adaptive maker and the best fixed width, on paired seeds. In the demo a visitor sees different seats side by side, the fixed makers are the field (16 or 20 ticks) and not the tuned rival (14, 19 or 64), and the learned markets hold no fixed maker. The headline's result reaches the page as text (item 5).
4. **Volatility 0.5, 1 or 2,** the sensitivity grid's levels, applied to both sigmas. Nothing is refitted. Each market lists the levels it offers, and the module refuses any other.
   **Release check, rule fixed now:** each of the 12 combinations runs on 200 demo seeds, 100,000-100,199, through `runMarket` in the shipped build under Node. It prints counts of halted and diverged runs and nothing else; it says nothing about who earns more. All 12 counts are recorded. A combination at 0.5 or 2 with any such run is not offered. If one at volatility 1 has any, work stops and the user decides, because dropping a headline market silently would be selective. 0 of 200 only bounds the rate below about 1.5% (95%), so a visitor can still meet such a run, and it is flagged.
5. **Caveats ship with the data, and the worker attaches them** to every `start` reply and batch result, so no result reaches the page without them. Every market carries the headline's result in all four cells in words, with the failed and repeated spread check of `learned-selective`, and says that there was one learning run per population. A separate list is added when the volatility is not 1.
6. **Demo seeds are 100,000 to 999,999,** in neither the training range nor the test range of ADR-006 (note of 2026-12-26 there; user approval). The module refuses any other seed, so no visitor's run is on a learning seed (in-sample) or a test seed. They are never used for tuning, learning or a reported result. `configs/seeds.json` is not changed: the runner has no demo mode, and its hash is in every recorded run. The page draws its first seed at random (spec section 8).
7. **A batch is a loop in the worker over `runMarket(seed)`,** one seed per task, so progress and cancel need no extra C++. It uses the same engine, summary accumulator and divergence rule as the evaluation. Halted and diverged runs are kept and flagged. The page is expected to use a second worker for a batch, so the live view keeps its frame rate.
8. **Reproducibility.** Math functions are compiled into the module, and WebAssembly arithmetic is specified exactly, so one build gives the same bits on every machine. The test compares a fixed-seed summary with a committed golden file, exactly, twice in one instance and once in a fresh one. The golden holds for one Emscripten version, one set of flags and one source state; a commit that changes it says why. It is a test fixture on one seed, not a result. CI and local use the same pinned Emscripten, 6.0.13 (CI moves from 3.1.74). Equality with native builds is still not promised (ADR-004).
9. **A live run ends at 10,000 steps,** the length every check used. Longer runs would need a new anchoring check (`config.hpp`).
10. **A module that aborts is reported once,** as a `dead` event, also when no command is waiting. Every later command fails with the code `dead`, and the page must create a new worker. (Added after review 1; approved in review 2.)
11. **Plain files for 8b.** The worker, loader, `.wasm` and data are separate files, and the page creates the `Worker` itself. No `SINGLE_FILE` and no blob worker: a worker takes its Content-Security-Policy from its own response, so 8b must serve these files under the route that gets the relaxed policy, and check that in a browser test.

## Alternatives considered

- **Owner tags as a new `OrderBook` method:** `orders(side)` already gives owners, and at one call per frame its cost does not matter.
- **A binary struct read through typed arrays:** faster, but both languages would have to agree on offsets.
- **embind:** more code in the module, and generated functions by default.
- **Configs and mixes compiled into the module:** the data could not be read or checked on its own.
- **An entry-threshold knob on one market:** the dealer would run with mixes learned in another regime.
- **One C++ call for the whole batch:** no progress and no cancel without callbacks.
- **Exact equality between native and WebAssembly as a test:** `exp` and `log` differ between C libraries.
