# Phase 0 walkthrough: skeleton and workflow

**Branch:** `phase-0-setup` · **Date:** 2026-11-13 · **Status:** advisor APPROVED (exit re-review); approved by the user 2026-11-13
**Spec:** `.10x/specs/2026-11-11-equilibrium-design.md` section 7, Phase 0 (revision 2.1)

Phase 0 builds nothing that simulates a market. It builds the things every later result depends on: integer-safe build settings, a core library that mechanically cannot pick up I/O or threads, a random number layer whose streams and consumption are pinned, a validated config, a test harness checked against vacuous passes, CI on three compilers, and the seven ADRs that fix the design decisions before any code depends on them.

## 1. What was built

### Decisions (ADRs)
`.10x/adrs/ADR-001` to `ADR-007`, all **Accepted** after the advisor's review: integer ticks and book structure; noise model and price anchor; information boundary, seats and ledger; RNG streams and determinism; learner feedback and payoff; evaluation protocol; competitive dealer model.

### Build
| What | Where |
|---|---|
| Root project, C++20, MinGW static link | `CMakeLists.txt:1`, `CMakeLists.txt:14` |
| Warnings as errors, our targets only | `cmake/warnings.cmake:7` (MSVC), `cmake/warnings.cmake:13` (GCC/Clang) |
| Pinned dependencies: nlohmann/json by SHA256, Catch2 by tag | `cmake/dependencies.cmake:8`, `cmake/dependencies.cmake:18` |
| Presets `gcc`, `clang-asan`, `msvc`; 120 s per-test timeout | `CMakePresets.json` |
| One MSVC route (Ninja + cl inside VsDevCmd), local and CI | `scripts/msvc.cmd` |
| CI: Linux GCC, Linux Clang + ASan/UBSan, Windows MSVC, Python 3.12 and 3.14 | `.github/workflows/ci.yml` |

### Random numbers (`equilibrium_core`)
| What | Where |
|---|---|
| Stream ids (fundamental, noise, informed, institutional, maker order, learner, arrival order) | `core/include/equilibrium/rng.hpp:22` |
| `deriveSeed`: SplitMix64 mix chained over (master, stream, index), formula pinned in the header | `rng.hpp:47`, `core/src/rng.cpp:14`, `core/src/rng.cpp:22` |
| `Rng` is move-only | `rng.hpp:57` |
| `uniform01` = top 53 bits x 2^-53 | `core/src/rng.cpp:42` |
| `uniformInt`: unbiased rejection, threshold = 2^64 mod n | `core/src/rng.cpp:49` |
| `normal`: Box-Muller, u1 = 1 - uniform01() so log is finite, no caching | `core/src/rng.cpp:65` |
| `poisson`: Knuth, lambda <= 100 | `core/src/rng.cpp:87`, `rng.hpp:98` |
| `categorical`: never returns a zero-weight index | `core/src/rng.cpp:102` |
| `shuffle`: Fisher-Yates over any random-access range | `rng.hpp:111` |

### Configuration
| What | Where |
|---|---|
| `RunConfig`, `MarketConfig`, `NoiseConfig`, ranges in comments | `core/include/equilibrium/config.hpp` |
| `validate()`: every range, NaN/inf, then cross-field rules only if their inputs passed | `core/src/config.cpp:60`, `core/src/config.cpp:91` |
| JSON parse without exceptions (`allow_exceptions=false`, `is_*` before every `get`) | `io/src/config_json.cpp:136`, `io/src/config_json.cpp:140` |
| Type rules per field kind (double, int64, uint64) | `io/src/config_json.cpp:54`, `:67`, `:83` |
| `validate()` runs only when the document is structurally clean | `io/src/config_json.cpp:180` |
| Canonical `toJson` (ordered keys, exact doubles) | `io/src/config_json.cpp:203` |
| Runner CLI: `--help`, `--version`, `--config <path>` | `apps/runner/cli.cpp:8`, `apps/runner/main.cpp:19` |

### Mechanical rule enforcement and test harness
| What | Where |
|---|---|
| Core dependency guard: forbidden headers, hard-rule-5 tokens (comments stripped), wrong file extensions, zero files scanned | `cmake/check_core_deps.cmake` (`:33`, `:64`, `:152`) |
| Guard self-test mode: passes only if the expected violation is reported | `cmake/check_core_deps.cmake:167` |
| `run_expect`: a process test passes only on the exact exit code and matching output | `cmake/run_expect.cmake:20`, `:38` |
| Test registration helpers; test-case count checked mechanically (74) | `tests/CMakeLists.txt:25`, `:37`, `:66`, `:133` |

### Tests
96 CTest tests, all passing on MinGW g++ 13.2 and MSVC (VS 2026) locally and on all CI jobs (section 3). They break down into 74 Catch2 test cases with 1,523 assertions, plus 22 process and guard tests.
- RNG: standard conformance (`tests/core/test_rng.cpp:124`), `deriveSeed` goldens from an independent Python derivation (`:133`), golden vectors for `uniform01`, `uniformInt`, `shuffle` and `categorical` from an independent Python mt19937_64 (`bernoulli` is pinned only indirectly, through `uniform01`) (`:154`), consumption counts (`:566`, `:591`), moments, chi-square, stream independence (`:632`).
- Config: every bound inside and outside, NaN and infinity, cross-field rules with every input set explicitly (`tests/core/test_config.cpp:40`, `:61`). No test pins a provisional default.
- JSON: type rules, unknown keys and sections, malformed input including `1e999`, round trip, and a golden built from an explicit non-default config (`tests/io/test_config_json.cpp:43`, `:381`).
- Python: `uv` project with ruff and pytest; one smoke test.

## 2. Design choices and why

1. **Code split by target into `core/`, `io/`, `apps/`, each with its own include directory.** The rule "the core uses only the standard library" is enforced by the build layout, not by convention: the core target cannot see nlohmann's headers.
2. **A dependency guard that runs as a test, with self-tests.** Spec rule: the core must stay buildable for WebAssembly. A guard that has never been seen to fail proves nothing, so every kind of failure has a fixture that must produce its own specific message. (Two forbidden patterns, the `nlohmann/` include prefix and the `random_device` token, have no fixture yet.)
3. **Our own samplers on `mt19937_64` (ADR-004).** `std::normal_distribution` and `std::shuffle` are implementation-defined and give different numbers on MSVC and libstdc++. `mt19937_64` itself is fixed by the standard (its 10,000th output is in the standard, and we test it).
4. **One stream per component, and two separate shuffle streams.** A paired seat swap only removes market noise if both runs consume the same random numbers. The arrival shuffle gets its own stream and a fixed-length slot list, because the number of informed-trader orders depends on the book. Sharing one stream would make every later maker shuffle diverge after the first difference. (The advisor caught this; it was my design error.)
5. **Fixed consumption per call.** Box-Muller without caching uses exactly two uniforms; noise draws every variate even when unused. This is what makes "common random numbers" true.
6. **Errors returned as values, never thrown.** Emscripten disables exception catching by default, so a throwing core would abort the browser demo.
7. **A missing JSON key keeps its default; an unknown key is an error.** Partial configs are convenient, and misspellings are still caught. Because a file alone then does not say what ran, run records must store `toJson` of the resolved config (stated in `config_json.hpp`).
8. **Integer overflow handled twice.** Config ranges bound a single trade at 10^14, and the ledger will use checked arithmetic in Phase 2 (ADR-001). Signed overflow is undefined behaviour, and UBSan runs in CI as a backstop.
9. **`-Wconversion -Wsign-conversion` on top of the spec's warnings.** These catch silent double-to-integer and sign conversions, which is exactly how a floating-point value could sneak into a price.
10. **MSVC through `VsDevCmd` + Ninja, not a Visual Studio generator.** One path works locally with VS 2026 and on CI images with VS 2022.
11. **Process tests check exit code and message (`run_expect`).** `WILL_FAIL` passes on any non-zero exit, including a crash; section 4 shows that it did exactly that.

## 3. Numbers, including the ones that went wrong

Phase 0 has no market sanity checks. Its "numbers" are test and CI results.

| Check | Result |
|---|---|
| Local CTest, MinGW g++ 13.2 | 96 / 96 |
| Local CTest, MSVC (VS Build Tools 2026) | 96 / 96 |
| Local CTest under real CMake 3.29.2 (driver T7) | 96 / 96 |
| CI run 1 (1c07000) | **Failed**: Linux GCC and Clang, 2 of 79 failed (guard script). MSVC and Python passed. |
| CI run 2 (dfbe251) | Passed, all 5 jobs, 79 tests |
| CI run 3 (d45cce6, final) | Passed, all 5 jobs, 96 tests |
| Sanitizers (ASan + UBSan) | No findings in any run |

Statistical test thresholds were fixed before running and stated in the test file. Each one is a bound of 5 standard errors computed from the theoretical variance, or a chi-square at the 99.99% level (27.86 for 6 degrees of freedom, 18.42 for 2, 25.74 for 5). The advisor re-derived every standard error and critical value.

**Weaker than hoped:**
- The guard is a *blocklist*. It catches what it lists, not "anything outside the standard library" (for example `<windows.h>` would pass). An allowlist is planned for Phase 2.
- The guard's comment stripper does not understand string literals.
- Finiteness of `normal()` rests partly on review: the bug it guards against (`u1 = uniform01()`) would fail a test only with probability 2^-53 per draw.
- Clang and Linux GCC are checked only in CI, never locally (no WSL).

## 4. What did not go to plan

1. **Both agents were killed by the 5-hour usage limit** mid-task and were resumed about four hours later. No work was lost.
2. **Pre-phase advisor review: CHANGES REQUIRED, 5 blocking.** The serious ones:
   - The shared shuffle stream (choice 4 above).
   - Config ranges that allowed `int64` overflow.
   - The spec's check 3 overclaimed equilibrium. You approved rewording spec 4.9, and the two-probability regime change in 4.3.
3. **CI run 1 failed, and exposed a vacuous pass.** The guard script ran in CMake's script mode without `cmake_minimum_required`, so CMake 3.31 on the runner treated `IN_LIST` as a syntax error. Local CMake 4.4 hid this. Worse, the two "must fail" self-tests *passed* on CI because the script crashed. Fixed with the policy line, and by making every expected-failure test check the exit code and message; each check was proven by a deliberate mutation.
4. **Exit advisor review: CHANGES REQUIRED, 3 blocking. Two were my mistakes:**
   - I committed Python `__pycache__` files before `.gitignore` existed.
   - When moving the unit-test seed out of the evaluation range, I picked 20,261,112, which is inside "1,000,000 and up", and wrote a comment claiming otherwise. The seed was kept (re-picking after tests pass invites seed-shopping) and the comment now says what is true: it is a raw engine seed, not a run master seed, so ADR-006 does not apply.
   - The third: tests pinned the provisional default values, against ADR-002. They now build from explicit configs. A mutation of all 15 defaults leaves every test green.
5. **Two leftover worktree folders** under `.claude/worktrees/` cannot be deleted while the graph-indexer plugin holds their database files open. They are gitignored and contain nothing else.

## 5. Five questions an interviewer might ask

**Q1. Why not use `std::normal_distribution` and `std::shuffle`?**
Their algorithms are implementation-defined, so MSVC and libstdc++ give different numbers from the same seed. That breaks reproducibility from a logged seed. `std::mt19937_64` is fully specified by the standard, so I keep it and write the samplers on top. Each is a few lines with a known correctness argument and a moment test. The samplers that use no libm (`uniform01`, `uniformInt`, `categorical`, `shuffle`) are also pinned by golden vectors from an independent Python implementation, so CI checks portability on three compilers. Anything using `log`, `exp` or `cos` is deterministic per platform only, because C libraries differ in the last bit.

**Q2. Why give every component its own random stream? Isn't one generator enough?**
For a single run, yes. But the evaluation compares two makers on the same seed, and the learner re-runs an episode with one strategy changed. Both comparisons only cancel market noise if the two runs see the same random numbers. With one shared generator, anything that changes how many numbers one component draws shifts every later draw for everyone. So each component has its own stream seeded from (master, stream, index), and each draws a fixed count per event. Even the shuffle of arriving orders runs over a fixed-length slot list, because the informed traders' decision to trade depends on the book. My first design used one shuffle stream for makers and arrivals; the review caught that it would desynchronise.

**Q3. Why is `uniformInt` unbiased?**
`raw % n` over 2^64 values is biased whenever n does not divide 2^64: the low residues get one extra preimage. I reject raw values below `2^64 mod n`, computed as `(0 - n) % n` in unsigned arithmetic. The remaining count is an exact multiple of n, so every residue is equally likely. The test uses n = 3 x 2^62, where plain modulo would give the lowest third probability 1/2 instead of 1/3, and the test fails if the rejection loop is removed (checked by mutation).

**Q4. How do you know your tests can fail?**
Partly because one didn't. The first CI run showed two "this must fail" tests passing because the script under test had crashed: CTest's `WILL_FAIL` cannot tell a crash from the failure you wanted. Since then, every negative test states the exact exit code and the message it expects. Every new check was proven by mutation: I broke the expectation or the code and confirmed the test fails with the right message. For the config tests I also changed all 15 default values in a scratch copy, to prove no test silently depends on them.

**Q5. Prices are integers. Can cash overflow `int64`?**
A single trade cannot. Prices are capped at 10^9 ticks and order sizes at 10^5 shares, so `qty * price` is at most 10^14, about 10^5 below `INT64_MAX`. A typical run's cumulative cash is around 10^14 too. But with every input at its maximum for a million steps, the sum could in principle exceed `INT64_MAX`. So the ledger (Phase 2) will check every add and multiply and stop the run with an error rather than wrap, because signed overflow is undefined behaviour. UBSan in CI is the second line of defence.

## 6. Exit conditions (spec section 7, Phase 0)

- [x] ADR-001 to ADR-007 written and accepted
- [x] `.claude/agents/driver.md`, `.claude/agents/advisor.md`, `CLAUDE.md`
- [x] CMake skeleton, presets, warnings, Catch2, JSON, `runner --help`
- [x] Config struct with validation; JSON parsing library; RNG streams and samplers with moment and determinism tests
- [x] `uv` project, ruff, pytest; `.gitignore`
- [x] CI workflow; private GitHub repo created and pushed (you approved it on 2026-11-11)
- [x] Build and `ctest` green on all three compilers (CI)
- [x] One advisor dispatch end to end with the `fable` frontmatter: the `advisor` agent type ran on `claude-fable-5-2` (the `driver` type ran on `claude-sonnet-5-5`), confirmed from the subagent transcripts

**CI:** run 43375151859 on d45cce6: Linux GCC, Linux Clang (ASan + UBSan), Windows MSVC, Python 3.12, Python 3.14 all passed.
