# Core dependency guard (CLAUDE.md hard rules 2 and 5). Fails if any header or
# source under SCAN_DIRS
#   - includes something equilibrium_core must never use: file or console I/O,
#     threads, atomics, clocks, or the JSON library (the core has to stay
#     buildable for WebAssembly); or
#   - includes a standard header that is not on the explicit allowlist
#     ALLOWED_STD_HEADERS below (so <sstream>, <locale>, <stdlib.h> or a
#     third-party header cannot slip in unseen); or
#   - has a quoted include that is neither "equilibrium/..." nor a bare file name of a
#     file that exists beside the including file; or
#   - has an include the guard cannot parse (a macro include, or one split over lines); or
#   - is under a directory named agents/ and breaks the information boundary (hard
#     rule 3, ADR-003, ADR-004): it may include only equilibrium/types.hpp,
#     order_book.hpp, agent.hpp, config.hpp, rng.hpp, equilibrium/dealer/*.hpp (the
#     competitive dealer's pure quote logic, ADR-010) and equilibrium/agents/*.hpp
#     (equilibrium/fundamental_oracle.hpp and
#     equilibrium/agents/informed_trader.hpp only in informed_trader.* files), and it
#     may not use the tokens forStream, deriveSeed, Stream::, RunConfig or run.seed
#     (no agent ever receives a seed). A bare include of a file beside the includer is
#     checked against these lists as "equilibrium/<directory>/<file>"; or
#   - is under a directory named dealer/ and breaks the same information boundary as
#     agents/ (hard rule 3, ADR-010): it may include only the agents/ allowlist above
#     (types, order_book, agent, config, rng) and equilibrium/dealer/*.hpp, so no
#     market, oracle, ledger, noise_flow, step sink or engine, and it may not use the
#     tokens forStream, deriveSeed, Stream::, RunConfig or run.seed; or
#   - names a std:: distribution or sampler (std::shuffle, std::sample,
#     std::generate_canonical, std::rand, std::srand, random_device,
#     default_random_engine; our own samplers only, ADR-004) or a <random> engine or
#     seed_seq, with or without spaces around ::. The one exception is std::mt19937_64 in
#     equilibrium/rng.hpp: it is the engine of equilibrium::Rng (ADR-004). Text inside //
#     and /* */ comments is ignored, but code after a closed block comment on the same
#     line is scanned; or
#   - is a file whose extension is not .hpp or .cpp (so a .h, .inl or .cc cannot
#     slip past the scan unseen).
# The guard also fails if it scanned no file at all, so a wrong SCAN_DIRS can never
# pass.
#
# Usage:
#   cmake -DSCAN_DIRS=<dir;dir> -P cmake/check_core_deps.cmake
#
# Self-test mode: with -DEXPECT_VIOLATION=<regex> the script succeeds only if it
# found at least one violation and the list of violations (not the report's
# introduction) matches the regex.
# Anything else (no violation, a different report, any other error) is a failure,
# so a script that crashes for the wrong reason can never pass as a self-test.

# Script mode (cmake -P) starts with the OLD policies of CMake 3.x unless the script
# asks for newer ones; without this, CMP0057 is unset and IN_LIST below is not an
# operator. Keep this in step with the root project's minimum version.
cmake_minimum_required(VERSION 3.25)

if(NOT DEFINED SCAN_DIRS OR SCAN_DIRS STREQUAL "")
    message(FATAL_ERROR "check_core_deps: SCAN_DIRS is not set")
endif()

set(FORBIDDEN_HEADERS
    iostream istream ostream fstream filesystem cstdio stdio.h
    thread mutex shared_mutex condition_variable future atomic
    semaphore latch barrier stop_token
    chrono ctime time.h
)
set(FORBIDDEN_PREFIXES "nlohmann/")

# Every angle-bracket include must be one of these (and not forbidden above). The
# list is the standard headers the core uses, plus a few harmless ones. Never add
# stream, locale, format, print or C .h headers: they pull in I/O or locale state.
set(ALLOWED_STD_HEADERS
    algorithm array bit cassert charconv climits cmath compare concepts cstddef
    cstdint deque functional initializer_list iterator limits list map memory
    numbers numeric optional random ranges set span string string_view tuple
    type_traits unordered_map utility variant vector
)

# What an agents/ file may include from equilibrium/ (hard rule 3). The oracle is
# allowed only in informed_trader.* files.
set(AGENTS_ALLOWED_INCLUDES
    equilibrium/types.hpp equilibrium/order_book.hpp equilibrium/agent.hpp
    equilibrium/config.hpp equilibrium/rng.hpp
    equilibrium/dealer/quote_params.hpp equilibrium/dealer/quote_builder.hpp
    equilibrium/dealer/quote_policy.hpp equilibrium/dealer/estimators.hpp
)
set(AGENTS_ORACLE_INCLUDE "equilibrium/fundamental_oracle.hpp")
set(AGENTS_INFORMED_INCLUDE "equilibrium/agents/informed_trader.hpp")
# A dealer/ file (competitive dealer quote logic, ADR-010) gets the agents/ allowlist
# above plus equilibrium/dealer/*.hpp, and never the oracle or informed_trader.
set(AGENTS_FORBIDDEN_TOKEN_REGEXES
    "forStream" "deriveSeed" "Stream::" "RunConfig" "run\\.seed"
)

# Matched against each line after comments are removed (hard rule 5). CMake regexes
# have no \b, so "not followed by an identifier character" is spelt out where a
# longer std:: name (std::random_access_iterator_tag) must not match.
set(FORBIDDEN_TOKEN_REGEXES
    "std::[A-Za-z_]*_distribution"
    "std::(ranges::)?shuffle"
    "std::generate_canonical"
    "std::(ranges::)?sample([^A-Za-z0-9_]|$)"
    "std::rand([^A-Za-z0-9_]|$)"
    "std::srand"
    "random_device"
    "default_random_engine"
)
# The other engines of <random> and seed_seq, matched as whole identifiers, so that
# "using namespace std" does not hide them.
set(FORBIDDEN_ENGINE_NAMES
    mt19937 mt19937_64 minstd_rand minstd_rand0 ranlux24 ranlux48 ranlux24_base
    ranlux48_base knuth_b philox4x32 philox4x64 linear_congruential_engine
    mersenne_twister_engine subtract_with_carry_engine discard_block_engine
    independent_bits_engine shuffle_order_engine philox_engine seed_seq
)
# The one file that may name an engine, and the one engine: equilibrium::Rng (ADR-004).
set(RNG_HEADER "equilibrium/rng.hpp")
set(RNG_ENGINE "mt19937_64")

set(violations "")
set(scanned 0)

foreach(scan_dir IN LISTS SCAN_DIRS)
    # Absolute, so that file(RELATIVE_PATH) below works when the guard is run by hand
    # from the repository root with relative directories.
    get_filename_component(dir "${scan_dir}" ABSOLUTE)
    if(NOT IS_DIRECTORY "${dir}")
        message(FATAL_ERROR "check_core_deps: not a directory: ${dir}")
    endif()
    file(GLOB_RECURSE all_files LIST_DIRECTORIES false "${dir}/*")
    foreach(path IN LISTS all_files)
        get_filename_component(extension "${path}" LAST_EXT)
        if(NOT extension STREQUAL ".hpp" AND NOT extension STREQUAL ".cpp")
            string(APPEND violations
                "\n  ${path}: unexpected file extension '${extension}' (only .hpp and "
                ".cpp files are scanned; rename it or extend the guard)")
            continue()
        endif()
        math(EXPR scanned "${scanned} + 1")
        get_filename_component(file_dir "${path}" DIRECTORY)
        get_filename_component(file_name "${path}" NAME)
        file(RELATIVE_PATH rel_path "${dir}" "${path}")
        get_filename_component(rel_dir "${rel_path}" DIRECTORY)
        string(REPLACE "/" ";" rel_parts "${rel_dir}")
        set(in_agents FALSE)
        if("agents" IN_LIST rel_parts)
            set(in_agents TRUE)
        endif()
        set(in_dealer FALSE)
        if("dealer" IN_LIST rel_parts)
            set(in_dealer TRUE)
        endif()
        file(READ "${path}" text)
        # Make the text safe to treat as a CMake list of lines.
        string(REPLACE "\r" "" text "${text}")
        string(REPLACE ";" "<semi>" text "${text}")
        string(REPLACE "[" "<lbracket>" text "${text}")
        string(REPLACE "]" "<rbracket>" text "${text}")
        # foreach(IN LISTS) keeps empty elements, so blank lines still count.
        string(REPLACE "\n" ";" lines "${text}")

        set(line_no 0)
        set(in_block FALSE)
        foreach(raw_line IN LISTS lines)
            math(EXPR line_no "${line_no} + 1")

            # Remove comments into `code`, tracking /* ... */ across lines.
            set(line "${raw_line}")
            set(code "")
            set(scanning TRUE)
            while(scanning)
                if(in_block)
                    string(FIND "${line}" "*/" end_pos)
                    if(end_pos EQUAL -1)
                        set(scanning FALSE)
                    else()
                        math(EXPR rest "${end_pos} + 2")
                        string(SUBSTRING "${line}" ${rest} -1 line)
                        set(in_block FALSE)
                    endif()
                else()
                    string(FIND "${line}" "//" slash_pos)
                    string(FIND "${line}" "/*" star_pos)
                    if(star_pos EQUAL -1 OR (NOT slash_pos EQUAL -1 AND slash_pos LESS star_pos))
                        # No block comment starts before any line comment.
                        if(NOT slash_pos EQUAL -1)
                            string(SUBSTRING "${line}" 0 ${slash_pos} line)
                        endif()
                        string(APPEND code "${line}")
                        set(scanning FALSE)
                    else()
                        string(SUBSTRING "${line}" 0 ${star_pos} before)
                        string(APPEND code "${before}")
                        math(EXPR rest "${star_pos} + 2")
                        string(SUBSTRING "${line}" ${rest} -1 line)
                        set(in_block TRUE)
                    endif()
                endif()
            endwhile()

            if(code MATCHES "^[ \t]*#[ \t]*include[ \t]*([<\"])([^>\"]+)[>\"]")
                set(opener "${CMAKE_MATCH_1}")
                set(included "${CMAKE_MATCH_2}")
                set(bad FALSE)
                if(included IN_LIST FORBIDDEN_HEADERS)
                    set(bad TRUE)
                endif()
                foreach(prefix IN LISTS FORBIDDEN_PREFIXES)
                    string(FIND "${included}" "${prefix}" pos)
                    if(pos EQUAL 0)
                        set(bad TRUE)
                    endif()
                endforeach()
                if(bad)
                    string(APPEND violations
                        "\n  ${path}:${line_no}: forbidden #include <${included}>")
                elseif(opener STREQUAL "<")
                    if(NOT included IN_LIST ALLOWED_STD_HEADERS)
                        string(APPEND violations
                            "\n  ${path}:${line_no}: #include <${included}> is not on the allowlist")
                    endif()
                else()
                    if(NOT included MATCHES "^equilibrium/")
                        if(included MATCHES "/" OR NOT EXISTS "${file_dir}/${included}")
                            string(APPEND violations
                                "\n  ${path}:${line_no}: #include \"${included}\" is not an "
                                "equilibrium/ header or a file beside this one")
                        else()
                            # A file beside this one: give it its equilibrium/ name, so the
                            # agents/ and dealer/ rules below apply to it.
                            string(REGEX REPLACE "^equilibrium(/|$)" "" sibling_dir "${rel_dir}")
                            if(NOT sibling_dir STREQUAL "")
                                string(APPEND sibling_dir "/")
                            endif()
                            set(included "equilibrium/${sibling_dir}${included}")
                        endif()
                    endif()
                endif()

                if(in_agents AND included MATCHES "^equilibrium/")
                    set(agent_ok FALSE)
                    if(included STREQUAL AGENTS_ORACLE_INCLUDE
                            OR included STREQUAL AGENTS_INFORMED_INCLUDE)
                        # The oracle header, and the header that exposes it
                        # (informed_trader.hpp includes it), only in informed_trader.*
                        # files, so no other agent gets the oracle type, even transitively.
                        if(file_name MATCHES "^informed_trader\\.")
                            set(agent_ok TRUE)
                        endif()
                    elseif(included IN_LIST AGENTS_ALLOWED_INCLUDES
                            OR included MATCHES "^equilibrium/agents/[^/]+\\.hpp$")
                        set(agent_ok TRUE)
                    endif()
                    if(NOT agent_ok)
                        string(APPEND violations
                            "\n  ${path}:${line_no}: agents/ file may not include "
                            "\"${included}\" (hard rule 3)")
                    endif()
                endif()

                if(in_dealer AND included MATCHES "^equilibrium/"
                        AND NOT included IN_LIST AGENTS_ALLOWED_INCLUDES
                        AND NOT included MATCHES "^equilibrium/dealer/[^/]+\\.hpp$")
                    string(APPEND violations
                        "\n  ${path}:${line_no}: dealer/ file may not include "
                        "\"${included}\" (hard rule 3)")
                endif()
            elseif(code MATCHES "^[ \t]*#[ \t]*include")
                string(APPEND violations
                    "\n  ${path}:${line_no}: #include that the guard cannot parse (a macro or a "
                    "split line)")
            endif()

            # "std :: shuffle" names the same thing as "std::shuffle".
            string(REGEX REPLACE "[ \t]*::[ \t]*" "::" code "${code}")

            foreach(name IN LISTS FORBIDDEN_ENGINE_NAMES)
                if(code MATCHES "(^|[^A-Za-z0-9_])${name}([^A-Za-z0-9_]|$)"
                        AND NOT (rel_path STREQUAL RNG_HEADER AND name STREQUAL RNG_ENGINE))
                    string(APPEND violations
                        "\n  ${path}:${line_no}: forbidden token '${name}' "
                        "(hard rule 5: use the equilibrium::Rng samplers)")
                endif()
            endforeach()

            foreach(regex IN LISTS FORBIDDEN_TOKEN_REGEXES)
                if(code MATCHES "(${regex})")
                    # Drop the character a "not followed by" pattern consumed.
                    string(REGEX REPLACE "[^A-Za-z0-9_:]+$" "" token "${CMAKE_MATCH_1}")
                    string(APPEND violations
                        "\n  ${path}:${line_no}: forbidden token '${token}' "
                        "(hard rule 5: use the equilibrium::Rng samplers)")
                endif()
            endforeach()

            if(in_dealer)
                foreach(regex IN LISTS AGENTS_FORBIDDEN_TOKEN_REGEXES)
                    if(code MATCHES "(${regex})")
                        set(token "${CMAKE_MATCH_1}")
                        string(APPEND violations
                            "
  ${path}:${line_no}: dealer/ file uses forbidden token "
                            "'${token}' (no dealer code ever receives a seed: ADR-004, "
                            "ADR-010)")
                    endif()
                endforeach()
            endif()

            if(in_agents)
                foreach(regex IN LISTS AGENTS_FORBIDDEN_TOKEN_REGEXES)
                    if(code MATCHES "(${regex})")
                        set(token "${CMAKE_MATCH_1}")
                        string(APPEND violations
                            "\n  ${path}:${line_no}: agents/ file uses forbidden token "
                            "'${token}' (no agent ever receives a seed: ADR-004, "
                            "advisor item 4)")
                    endif()
                endforeach()
            endif()
        endforeach()
    endforeach()
endforeach()

# A scan that saw no source file proves nothing (wrong or empty SCAN_DIRS).
if(scanned EQUAL 0)
    message(FATAL_ERROR
        "check_core_deps: 0 files scanned under '${SCAN_DIRS}'; the scan directories "
        "are wrong or empty, so a pass would prove nothing.${violations}")
endif()

set(report "")
if(violations)
    string(CONCAT report
        "check_core_deps: equilibrium_core must depend on the standard library only "
        "(only allowlisted standard headers; no I/O, threads, atomics, clocks or "
        "JSON), use its own samplers (no std:: distributions or samplers, "
        "std::shuffle or random_device), keep agents/ behind the information "
        "boundary (no engine, ledger, step sink, seeds or streams; the oracle only "
        "in informed_trader.*) and keep dealer/ behind the same boundary, and contain only .hpp and .cpp files.${violations}")
endif()

if(DEFINED EXPECT_VIOLATION)
    if(NOT violations)
        message(FATAL_ERROR
            "check_core_deps self-test: expected a violation matching "
            "'${EXPECT_VIOLATION}', found none (${scanned} files scanned)")
    endif()
    if(NOT violations MATCHES "${EXPECT_VIOLATION}")
        message(FATAL_ERROR
            "check_core_deps self-test: expected a violation matching "
            "'${EXPECT_VIOLATION}', but the report was:
${report}")
    endif()
    message(STATUS "check_core_deps self-test: found the expected violation:${violations}")
    return()
endif()

if(violations)
    message(FATAL_ERROR "${report}")
endif()

message(STATUS "check_core_deps: ${scanned} files scanned, no forbidden includes or tokens")
