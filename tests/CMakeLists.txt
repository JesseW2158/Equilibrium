include(Catch)  # from Catch2's extras dir, see cmake/dependencies.cmake

# One executable for every Catch2 source.
add_executable(equilibrium_tests
    core/test_rng.cpp
    core/test_config.cpp
    io/test_config_json.cpp
    apps/test_cli.cpp
)
target_link_libraries(equilibrium_tests PRIVATE
    Catch2::Catch2WithMain
    equilibrium_core
    equilibrium_io
    runner_cli
    equilibrium_warnings
)
catch_discover_tests(equilibrium_tests)

# Process tests on the runner binary. Each one goes through cmake/run_expect.cmake,
# which checks the exact exit code AND the output, so a crash (segfault, sanitizer
# abort) can never pass as an expected failure. Regexes are written as bracket
# arguments so that backslashes reach the script untouched.
set(EQUILIBRIUM_RUN_EXPECT_SCRIPT "${PROJECT_SOURCE_DIR}/cmake/run_expect.cmake")

# equilibrium_add_runner_test(NAME <name> EXIT <int> [ARGS <arg>...]
#                             [STDOUT <regex>] [STDERR <regex>])
function(equilibrium_add_runner_test)
    cmake_parse_arguments(PARSE_ARGV 0 T "" "NAME;EXIT;STDOUT;STDERR" "ARGS")
    set(define_args "-DCMD=$<TARGET_FILE:runner>" "-DEXPECT_EXIT=${T_EXIT}")
    if(T_ARGS)
        # The script takes ARGS as a ;-list; escape the separator so that add_test
        # keeps it inside a single -D argument.
        list(JOIN T_ARGS "\;" joined_args)
        list(APPEND define_args "-DARGS=${joined_args}")
    endif()
    if(T_STDOUT)
        list(APPEND define_args "-DEXPECT_STDOUT=${T_STDOUT}")
    endif()
    if(T_STDERR)
        list(APPEND define_args "-DEXPECT_STDERR=${T_STDERR}")
    endif()
    add_test(NAME ${T_NAME}
        COMMAND ${CMAKE_COMMAND} ${define_args} -P "${EQUILIBRIUM_RUN_EXPECT_SCRIPT}")
endfunction()

set(EQUILIBRIUM_CONFIG_FIXTURES "${CMAKE_CURRENT_SOURCE_DIR}/fixtures/configs")

equilibrium_add_runner_test(NAME runner_help EXIT 0
    ARGS --help
    STDOUT [=[Usage: runner]=])

equilibrium_add_runner_test(NAME runner_version EXIT 0
    ARGS --version
    STDOUT [=[equilibrium runner 0\.1\.0]=])

equilibrium_add_runner_test(NAME runner_unknown_flag EXIT 2
    ARGS --bogus
    STDERR [=[unknown argument: --bogus]=])

equilibrium_add_runner_test(NAME runner_config_valid EXIT 0
    ARGS --config "${EQUILIBRIUM_CONFIG_FIXTURES}/valid_partial.json"
    STDOUT [=["run"]=])

equilibrium_add_runner_test(NAME runner_config_invalid EXIT 2
    ARGS --config "${EQUILIBRIUM_CONFIG_FIXTURES}/invalid_range.json"
    STDERR [=[config error: run\.steps:]=])

equilibrium_add_runner_test(NAME runner_config_missing_file EXIT 2
    ARGS --config "${EQUILIBRIUM_CONFIG_FIXTURES}/does_not_exist.json"
    STDERR [=[cannot open config file]=])

# Core dependency guard: the core must stay buildable for WebAssembly.
set(EQUILIBRIUM_GUARD_SCRIPT "${PROJECT_SOURCE_DIR}/cmake/check_core_deps.cmake")

add_test(NAME core_dependency_guard
    COMMAND ${CMAKE_COMMAND}
        "-DSCAN_DIRS=${PROJECT_SOURCE_DIR}/core/include;${PROJECT_SOURCE_DIR}/core/src"
        -P "${EQUILIBRIUM_GUARD_SCRIPT}"
)

# Proves the guard can fail, and for the right reason: the fixture includes
# <iostream>, and the guard must report exactly that (EXPECT_VIOLATION).
add_test(NAME core_dependency_guard_selftest
    COMMAND ${CMAKE_COMMAND}
        "-DSCAN_DIRS=${CMAKE_CURRENT_SOURCE_DIR}/fixtures/dep_guard_bad"
        [=[-DEXPECT_VIOLATION=bad_include\.hpp:[0-9]+: forbidden #include <iostream>]=]
        -P "${EQUILIBRIUM_GUARD_SCRIPT}"
)

# Hard rule 5: the guard rejects a std:: distribution used in code.
add_test(NAME core_dependency_guard_tokens_selftest
    COMMAND ${CMAKE_COMMAND}
        "-DSCAN_DIRS=${CMAKE_CURRENT_SOURCE_DIR}/fixtures/dep_guard_bad_tokens"
        [=[-DEXPECT_VIOLATION=bad_distribution\.hpp:[0-9]+: forbidden token 'std::normal_distribution']=]
        -P "${EQUILIBRIUM_GUARD_SCRIPT}"
)

# ...but not the same names inside comments, nor an #include <random>.
add_test(NAME core_dependency_guard_comments_ok
    COMMAND ${CMAKE_COMMAND}
        "-DSCAN_DIRS=${CMAKE_CURRENT_SOURCE_DIR}/fixtures/dep_guard_good"
        -P "${EQUILIBRIUM_GUARD_SCRIPT}"
)
