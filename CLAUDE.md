# Equilibrium

C++20 market-making simulator (limit order book, noise, informed and institutional
traders, competing market makers, a regret-matching learner) with a Python analysis
layer and, last, a watch-only WebAssembly demo.

Read before working: `.10x/specs/2026-11-11-equilibrium-design.md` (the design),
`.10x/adrs/` (decisions with reasons), `.10x/status.md` and `.10x/handoff.md` (where
things stand).

## Layout

| Path | What |
|---|---|
| `core/include/equilibrium/`, `core/src/` | `equilibrium_core` static library. Standard library only. |
| `io/include/equilibrium_io/`, `io/src/` | `equilibrium_io`: JSON <-> `Config` (nlohmann/json). |
| `apps/runner/` | `runner` executable. File I/O and CLI live here. |
| `tests/` | Catch2 v3 tests, registered with CTest. |
| `web/bindings/` | `equilibrium_web`: snapshot, live run and batch run for the demo, plus the WebAssembly exports. ADR-013. |
| `web/wrapper/`, `web/scripts/`, `web/test/` | TypeScript worker host and client, data and release scripts, module test. |
| `web/data/strategies.json` | The demo's frozen markets. Written by `web/scripts/build-data.mjs`, never by hand. |
| `cmake/` | Build helpers, including the core dependency guard. |
| `scripts/` | Developer helpers (e.g. the MSVC environment wrapper). |
| `python/` | `uv` project: analysis, metrics, plots, pytest. |
| `data/sim_results/` | Simulation output. Gitignored. |

## Build and test

Presets are in `CMakePresets.json`; build trees go to `build/<preset>/`.

```sh
# GCC or Clang (Linux CI; MinGW g++ locally on Windows)
cmake --preset gcc && cmake --build --preset gcc && ctest --preset gcc
cmake --preset clang-asan && cmake --build --preset clang-asan && ctest --preset clang-asan

# MSVC on Windows: cl.exe is not on PATH, so run inside the VS developer environment
scripts\msvc.cmd cmake --preset msvc
scripts\msvc.cmd cmake --build --preset msvc
scripts\msvc.cmd ctest --preset msvc

# Runner
build/gcc/apps/runner/runner --help

# Demo module and wrapper (Emscripten 6.0.13, Node 24; emsdk_env.sh sourced)
emcmake cmake --preset web && cmake --build --preset web
cd web && npm ci && npm run check && npm test && npm run test:module && npm run dist

# Python
cd python && uv sync && uv run ruff check . && uv run ruff format --check . && uv run pytest
```

## Hard rules

These are the rules most easily broken by accident. Each has an ADR.

1. **Integer prices.** `Price`, `Qty` and `Cash` are `int64_t`. No floating-point price
   anywhere in the book. A `double` becomes a price only by flooring (bids) or ceiling
   (asks). ADR-001.
2. **Dependency-free core.** `equilibrium_core` uses only the standard library: no file
   I/O, no `<iostream>`, `<fstream>`, `<cstdio>`, `<filesystem>`, no threads or atomics,
   no JSON library. It must stay buildable for the browser. Enforced by the
   `core_dependency_guard` CTest test.
3. **Information boundary.** Only `InformedTrader` may see the fundamental value. Only
   the engine submits or cancels orders; agents return requests. ADR-003.
4. **Makers are reshuffled every step.** ADR-003.
5. **Our own samplers.** No `std::*_distribution` and no `std::shuffle`; use
   `equilibrium::Rng`. One stream per component. ADR-004.
6. **Statistics, not anecdotes.** Every sanity check is a statistic over many seeds with
   a threshold stated in advance. Test seeds (1,000,000 and up) are never used for
   tuning. ADR-006.
7. **No tuning to win.** Never adjust parameters until the adaptive maker wins. A null or
   negative result is reported as it is.

## Code conventions

- Namespace `equilibrium` (`equilibrium::io` for the JSON library).
- Types `PascalCase`; functions `camelCase`; data members of plain structs `snake_case`
  (they match JSON keys); private members `snake_case_` with a trailing underscore.
- Warnings are errors: `/W4 /WX /permissive-` on MSVC, `-Wall -Wextra -Wpedantic
  -Wconversion -Wshadow -Werror` elsewhere. Third-party code is included as SYSTEM.
- Tests first. A test is written and seen to fail before the code that makes it pass.
- Public headers (`core/include`, `io/include`) and ADRs change only with the
  orchestrator's approval.
