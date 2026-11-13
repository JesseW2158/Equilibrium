# Core dependency guard (CLAUDE.md hard rule 2). Fails if any header or source
# under SCAN_DIRS includes something equilibrium_core must never use: file or
# console I/O, threads, atomics, or the JSON library. The core has to stay
# buildable for WebAssembly.
#
# Usage:
#   cmake -DSCAN_DIRS=<dir;dir> -P cmake/check_core_deps.cmake

if(NOT DEFINED SCAN_DIRS OR SCAN_DIRS STREQUAL "")
    message(FATAL_ERROR "check_core_deps: SCAN_DIRS is not set")
endif()

set(FORBIDDEN_HEADERS
    iostream istream ostream fstream filesystem cstdio stdio.h
    thread mutex shared_mutex condition_variable future atomic
    semaphore latch barrier stop_token
)
set(FORBIDDEN_PREFIXES "nlohmann/")

set(violations "")
set(scanned 0)

foreach(dir IN LISTS SCAN_DIRS)
    if(NOT IS_DIRECTORY "${dir}")
        message(FATAL_ERROR "check_core_deps: not a directory: ${dir}")
    endif()
    file(GLOB_RECURSE sources "${dir}/*.hpp" "${dir}/*.cpp")
    foreach(path IN LISTS sources)
        math(EXPR scanned "${scanned} + 1")
        file(READ "${path}" text)
        # Make the text safe to treat as a CMake list of lines.
        string(REPLACE "\r" "" text "${text}")
        string(REPLACE ";" "<semi>" text "${text}")
        string(REPLACE "[" "<lbracket>" text "${text}")
        string(REPLACE "]" "<rbracket>" text "${text}")
        string(REPLACE "\n" ";" lines "${text}")

        set(line_no 0)
        foreach(line IN LISTS lines)
            math(EXPR line_no "${line_no} + 1")
            if(line MATCHES "^[ \t]*#[ \t]*include[ \t]*[<\"]([^>\"]+)[>\"]")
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
        endforeach()
    endforeach()
endforeach()

if(violations)
    message(FATAL_ERROR
        "check_core_deps: equilibrium_core must depend on the standard library only "
        "(no I/O, threads, atomics or JSON).${violations}")
endif()

message(STATUS "check_core_deps: ${scanned} files scanned, no forbidden includes")
