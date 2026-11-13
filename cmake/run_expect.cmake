# Runs a command and checks HOW it finished, so that a crash can never pass as an
# expected failure (CTest's WILL_FAIL accepts any non-zero exit, including a
# segfault or a sanitizer abort; PASS_REGULAR_EXPRESSION ignores the exit code).
#
# Usage:
#   cmake -DCMD=<executable> [-DARGS=<a;b;c>] -DEXPECT_EXIT=<int>
#         [-DEXPECT_STDOUT=<regex>] [-DEXPECT_STDERR=<regex>]
#         [-DWORKING_DIRECTORY=<dir>] -P cmake/run_expect.cmake
#
# Passes only if the exit code equals EXPECT_EXIT and every given regex matches.
# On failure it prints the actual exit code, stdout and stderr.

# Script mode (cmake -P) starts with the OLD policies of CMake 3.x unless the script
# asks for newer ones. Keep this in step with the root project's minimum version.
cmake_minimum_required(VERSION 3.25)

if(NOT DEFINED CMD OR CMD STREQUAL "")
    message(FATAL_ERROR "run_expect: CMD is not set")
endif()
if(NOT DEFINED EXPECT_EXIT OR NOT EXPECT_EXIT MATCHES "^-?[0-9]+$")
    message(FATAL_ERROR "run_expect: EXPECT_EXIT must be an integer, got '${EXPECT_EXIT}'")
endif()

# An expectation that is present but empty would match everything: refuse it. Tests
# are written with DEFINED, never with truthiness, so a regex such as 0, N or one
# ending in -NOTFOUND is still an expectation.
foreach(name EXPECT_STDOUT EXPECT_STDERR)
    if(DEFINED ${name} AND "${${name}}" STREQUAL "")
        message(FATAL_ERROR "run_expect: ${name} is defined but empty (it would match anything)")
    endif()
endforeach()

set(extra_args "")
if(DEFINED WORKING_DIRECTORY AND NOT WORKING_DIRECTORY STREQUAL "")
    list(APPEND extra_args WORKING_DIRECTORY "${WORKING_DIRECTORY}")
endif()

execute_process(
    COMMAND "${CMD}" ${ARGS}
    RESULT_VARIABLE exit_code
    OUTPUT_VARIABLE out
    ERROR_VARIABLE err
    ${extra_args}
)

set(problems "")

# RESULT_VARIABLE holds the exit code as text, or a description such as
# "Segmentation fault" or "The process terminated abnormally" for a crash, so a
# string comparison is exactly what we want.
if(NOT "${exit_code}" STREQUAL "${EXPECT_EXIT}")
    string(APPEND problems
        "\n  exit code: expected ${EXPECT_EXIT}, got '${exit_code}'")
endif()
if(DEFINED EXPECT_STDOUT AND NOT out MATCHES "${EXPECT_STDOUT}")
    string(APPEND problems
        "\n  stdout: expected a match for '${EXPECT_STDOUT}'")
endif()
if(DEFINED EXPECT_STDERR AND NOT err MATCHES "${EXPECT_STDERR}")
    string(APPEND problems
        "\n  stderr: expected a match for '${EXPECT_STDERR}'")
endif()

if(problems)
    message(FATAL_ERROR
        "run_expect: ${CMD} ${ARGS}\nmismatch:${problems}\n"
        "actual exit code: '${exit_code}'\n"
        "actual stdout:\n${out}\n"
        "actual stderr:\n${err}")
endif()

message(STATUS "run_expect: exit code ${exit_code} and output as expected")
