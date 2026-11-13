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

# Process tests on the runner binary.
add_test(NAME runner_help COMMAND runner --help)
set_tests_properties(runner_help PROPERTIES PASS_REGULAR_EXPRESSION "Usage: runner")

add_test(NAME runner_version COMMAND runner --version)
set_tests_properties(runner_version PROPERTIES PASS_REGULAR_EXPRESSION "0\.1\.0")

add_test(NAME runner_unknown_flag COMMAND runner --bogus)
set_tests_properties(runner_unknown_flag PROPERTIES WILL_FAIL TRUE)

set(EQUILIBRIUM_CONFIG_FIXTURES "${CMAKE_CURRENT_SOURCE_DIR}/fixtures/configs")

add_test(NAME runner_config_valid
    COMMAND runner --config "${EQUILIBRIUM_CONFIG_FIXTURES}/valid_partial.json")
set_tests_properties(runner_config_valid PROPERTIES PASS_REGULAR_EXPRESSION "\"run\"")

add_test(NAME runner_config_invalid
    COMMAND runner --config "${EQUILIBRIUM_CONFIG_FIXTURES}/invalid_range.json")
set_tests_properties(runner_config_invalid PROPERTIES WILL_FAIL TRUE)

add_test(NAME runner_config_missing_file
    COMMAND runner --config "${EQUILIBRIUM_CONFIG_FIXTURES}/does_not_exist.json")
set_tests_properties(runner_config_missing_file PROPERTIES WILL_FAIL TRUE)

# Core dependency guard: the core must stay buildable for WebAssembly.
set(EQUILIBRIUM_GUARD_SCRIPT "${PROJECT_SOURCE_DIR}/cmake/check_core_deps.cmake")

add_test(NAME core_dependency_guard
    COMMAND ${CMAKE_COMMAND}
        "-DSCAN_DIRS=${PROJECT_SOURCE_DIR}/core/include;${PROJECT_SOURCE_DIR}/core/src"
        -P "${EQUILIBRIUM_GUARD_SCRIPT}"
)

# Proves the guard can fail: the fixture includes <iostream>.
add_test(NAME core_dependency_guard_selftest
    COMMAND ${CMAKE_COMMAND}
        "-DSCAN_DIRS=${CMAKE_CURRENT_SOURCE_DIR}/fixtures/dep_guard_bad"
        -P "${EQUILIBRIUM_GUARD_SCRIPT}"
)
set_tests_properties(core_dependency_guard_selftest PROPERTIES WILL_FAIL TRUE)

# Hard rule 5: the guard rejects a std:: distribution used in code.
add_test(NAME core_dependency_guard_tokens_selftest
    COMMAND ${CMAKE_COMMAND}
        "-DSCAN_DIRS=${CMAKE_CURRENT_SOURCE_DIR}/fixtures/dep_guard_bad_tokens"
        -P "${EQUILIBRIUM_GUARD_SCRIPT}"
)
set_tests_properties(core_dependency_guard_tokens_selftest PROPERTIES WILL_FAIL TRUE)

# ...but not the same names inside comments, nor an #include <random>.
add_test(NAME core_dependency_guard_comments_ok
    COMMAND ${CMAKE_COMMAND}
        "-DSCAN_DIRS=${CMAKE_CURRENT_SOURCE_DIR}/fixtures/dep_guard_good"
        -P "${EQUILIBRIUM_GUARD_SCRIPT}"
)
