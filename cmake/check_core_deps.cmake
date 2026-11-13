# Core dependency guard (CLAUDE.md hard rules 2 and 5). Fails if any header or
# source under SCAN_DIRS
#   - includes something equilibrium_core must never use: file or console I/O,
#     threads, atomics, clocks, or the JSON library (the core has to stay
#     buildable for WebAssembly); or
#   - names a std:: distribution or sampler (std::shuffle, std::sample,
#     std::generate_canonical, std::rand, std::srand, random_device,
#     default_random_engine; our own samplers only, ADR-004). Text inside // and
#     /* */ comments is ignored, but code after a closed block comment on the same
#     line is scanned; or
#   - is a file whose extension is not .hpp or .cpp (so a .h, .inl or .cc cannot
#     slip past the scan unseen).
# The guard also fails if it scanned no file at all, so a wrong SCAN_DIRS can never
# pass. It is a blocklist; an allowlist is planned for Phase 2.
#
# Usage:
#   cmake -DSCAN_DIRS=<dir;dir> -P cmake/check_core_deps.cmake
#
# Self-test mode: with -DEXPECT_VIOLATION=<regex> the script succeeds only if it
# found at least one violation and the full violation report matches the regex.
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

set(violations "")
set(scanned 0)

foreach(dir IN LISTS SCAN_DIRS)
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

            if(code MATCHES "^[ \t]*#[ \t]*include[ \t]*[<\"]([^>\"]+)[>\"]")
                set(included "${CMAKE_MATCH_1}")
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
                endif()
            endif()

            foreach(regex IN LISTS FORBIDDEN_TOKEN_REGEXES)
                if(code MATCHES "(${regex})")
                    # Drop the character a "not followed by" pattern consumed.
                    string(REGEX REPLACE "[^A-Za-z0-9_:]+$" "" token "${CMAKE_MATCH_1}")
                    string(APPEND violations
                        "\n  ${path}:${line_no}: forbidden token '${token}' "
                        "(hard rule 5: use the equilibrium::Rng samplers)")
                endif()
            endforeach()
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
        "(no I/O, threads, atomics, clocks or JSON) and use its own samplers "
        "(no std:: distributions or samplers, std::shuffle or random_device), and "
        "contain only .hpp and .cpp files.${violations}")
endif()

if(DEFINED EXPECT_VIOLATION)
    if(NOT violations)
        message(FATAL_ERROR
            "check_core_deps self-test: expected a violation matching "
            "'${EXPECT_VIOLATION}', found none (${scanned} files scanned)")
    endif()
    if(NOT report MATCHES "${EXPECT_VIOLATION}")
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
