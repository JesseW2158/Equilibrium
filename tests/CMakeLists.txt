include(Catch)  # from Catch2's extras dir, see cmake/dependencies.cmake

# One executable for every Catch2 source.
add_executable(equilibrium_tests
    core/test_rng.cpp
    core/test_market.cpp
    core/test_noise_flow.cpp
    core/test_config.cpp
    core/test_order_book.cpp
    core/reference_book.cpp
    core/book_fuzz.cpp
    core/test_reference_book.cpp
    core/test_order_book_differential.cpp
    core/test_ledger.cpp
    core/test_book_view.cpp
    core/test_fixed_spread_maker.cpp
    core/test_informed_trader.cpp
    core/test_institutional_trader.cpp
    core/test_engine.cpp
    core/test_engine_crn.cpp
    core/test_engine_traders.cpp
    core/test_engine_scripted.cpp
    core/test_engine_state.cpp
    core/test_engine_makers.cpp
    core/test_engine_pre_arrival.cpp
    core/test_run_summary.cpp
    core/test_estimators.cpp
    core/test_quote_builder.cpp
    core/test_quote_policy.cpp
    core/test_competitive_dealer.cpp
    core/test_regret_learner.cpp
    core/test_learn_profiles.cpp
    core/test_learning_session.cpp
    core/test_divergence.cpp
    io/test_config_json.cpp
    io/test_learn_json.cpp
    apps/test_cli.cpp
    apps/test_output.cpp
    apps/test_edge.cpp
    apps/test_dealer_export.cpp
    apps/test_dealer_tools.cpp
    apps/test_dealer_shadow.cpp
    apps/test_seed_manifest.cpp
    apps/test_parallel.cpp
    apps/test_quote_log.cpp
    apps/test_mode_files.cpp
    apps/test_modes.cpp
    apps/test_plumbing_inputs.cpp
    web/test_demo_data.cpp
    web/test_live_session.cpp
    web/test_demo_api.cpp
)
# The core's private headers (core/src/*_detail.hpp), for tests of internal arithmetic.
target_include_directories(equilibrium_tests PRIVATE "${PROJECT_SOURCE_DIR}/core/src")
target_link_libraries(equilibrium_tests PRIVATE
    Catch2::Catch2WithMain
    equilibrium_core
    equilibrium_io
    equilibrium_web
    runner_cli
    runner_output
    runner_modes
    dealer_tools_lib
    nlohmann_json::nlohmann_json
    equilibrium_warnings
)
# Where the config fixtures live, so the tests do not depend on __FILE__.
target_compile_definitions(equilibrium_tests PRIVATE
    EQUILIBRIUM_TEST_FIXTURES_DIR="${CMAKE_CURRENT_SOURCE_DIR}/fixtures"
    EQUILIBRIUM_REPO_CONFIGS_DIR="${PROJECT_SOURCE_DIR}/configs")
# Two registrations that partition the test cases. Cases tagged [slow] run a full fuzz
# tier (about 3x10^5 operations, each followed by a full comparison of two books); they
# take about 10 s on gcc Debug and 30 s on MSVC Debug locally, and CI runners are
# slower, so they get a longer timeout than the preset's 120 s. Hidden cases ([.long])
# match neither spec and are run by hand. `ctest -LE slow` skips the slow cases.
catch_discover_tests(equilibrium_tests TEST_SPEC "~[slow]")
catch_discover_tests(equilibrium_tests TEST_SPEC "[slow]" PROPERTIES TIMEOUT 600 LABELS slow)

# Expected number of Catch2 test cases (TEST_CASE) in equilibrium_tests. Update it
# whenever a test case is added or removed. The test below fails when the binary
# reports a different count, so a test file that silently stops being compiled in,
# or a test case lost in a merge, cannot go unnoticed. The count is of the binary's
# own --list-tests, not of CTest's registrations; both come from the same list
# (catch_discover_tests asks the binary), so they agree.
# Hidden test cases (tag [.long]) are not listed by --list-tests and are not counted:
# 570 listed test cases (two more, hidden, in the sources).
set(EQUILIBRIUM_EXPECTED_TEST_CASES 570)

# Process tests. Each one goes through cmake/run_expect.cmake, which checks the exact
# exit code AND the output, so a crash (segfault, sanitizer abort) can never pass as
# an expected failure. Regexes are written as bracket arguments so that backslashes
# reach the script untouched.
set(EQUILIBRIUM_RUN_EXPECT_SCRIPT "${PROJECT_SOURCE_DIR}/cmake/run_expect.cmake")

# equilibrium_add_expect_test(NAME <name> COMMAND <exe> EXIT <int> [ARGS <arg>...]
#                             [STDOUT <regex>] [STDERR <regex>])
# Optional values are tested with DEFINED, never with truthiness: a regex such as
# 0, N or one ending in -NOTFOUND is false to if(), yet is a real expectation.
function(equilibrium_add_expect_test)
    cmake_parse_arguments(PARSE_ARGV 0 T "" "NAME;COMMAND;EXIT;STDOUT;STDERR" "ARGS")
    if(DEFINED T_UNPARSED_ARGUMENTS OR DEFINED T_KEYWORDS_MISSING_VALUES)
        message(FATAL_ERROR
            "equilibrium_add_expect_test: unparsed arguments '${T_UNPARSED_ARGUMENTS}', "
            "keywords without a value '${T_KEYWORDS_MISSING_VALUES}'")
    endif()
    if(NOT DEFINED T_NAME OR NOT DEFINED T_COMMAND OR NOT DEFINED T_EXIT)
        message(FATAL_ERROR "equilibrium_add_expect_test: NAME, COMMAND and EXIT are required")
    endif()
    set(define_args "-DCMD=${T_COMMAND}" "-DEXPECT_EXIT=${T_EXIT}")
    if(DEFINED T_ARGS)
        # The script takes ARGS as a ;-list; escape the separator so that add_test
        # keeps it inside a single -D argument.
        list(JOIN T_ARGS "\;" joined_args)
        list(APPEND define_args "-DARGS=${joined_args}")
    endif()
    if(DEFINED T_STDOUT)
        list(APPEND define_args "-DEXPECT_STDOUT=${T_STDOUT}")
    endif()
    if(DEFINED T_STDERR)
        list(APPEND define_args "-DEXPECT_STDERR=${T_STDERR}")
    endif()
    add_test(NAME ${T_NAME}
        COMMAND ${CMAKE_COMMAND} ${define_args} -P "${EQUILIBRIUM_RUN_EXPECT_SCRIPT}")
endfunction()

# equilibrium_add_runner_test(NAME <name> EXIT <int> [ARGS <arg>...]
#                             [STDOUT <regex>] [STDERR <regex>])
function(equilibrium_add_runner_test)
    cmake_parse_arguments(PARSE_ARGV 0 T "" "NAME;EXIT;STDOUT;STDERR" "ARGS")
    if(DEFINED T_UNPARSED_ARGUMENTS OR DEFINED T_KEYWORDS_MISSING_VALUES)
        message(FATAL_ERROR
            "equilibrium_add_runner_test: unparsed arguments '${T_UNPARSED_ARGUMENTS}', "
            "keywords without a value '${T_KEYWORDS_MISSING_VALUES}'")
    endif()
    set(forwarded "")
    foreach(keyword IN ITEMS NAME EXIT STDOUT STDERR)
        if(DEFINED T_${keyword})
            list(APPEND forwarded ${keyword} "${T_${keyword}}")
        endif()
    endforeach()
    if(DEFINED T_ARGS)
        list(APPEND forwarded ARGS ${T_ARGS})
    endif()
    equilibrium_add_expect_test(COMMAND "$<TARGET_FILE:runner>" ${forwarded})
endfunction()

equilibrium_add_expect_test(NAME equilibrium_tests_case_count
    COMMAND "$<TARGET_FILE:equilibrium_tests>" EXIT 0
    ARGS --list-tests
    STDOUT "[^0-9]${EQUILIBRIUM_EXPECTED_TEST_CASES} test cases")

# dealer_tools (ADR-010 s4): the process-level checks; the statistics are tested in
# tests/apps/test_dealer_tools.cpp.
equilibrium_add_expect_test(NAME dealer_tools_help EXIT 0
    COMMAND "$<TARGET_FILE:dealer_tools>"
    ARGS --help
    STDOUT [=[Usage: dealer_tools measure]=])

equilibrium_add_expect_test(NAME dealer_tools_refuses_gate_seed EXIT 2
    COMMAND "$<TARGET_FILE:dealer_tools>"
    ARGS measure --run-dir "${CMAKE_CURRENT_BINARY_DIR}/no_such_dir" --seed 51000
    STDERR [=[reserved]=])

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

# The fixture sets run.seed (7) and run.steps, not noise.p_market: the output must
# show the seed from the file AND a key the file does not set (so the resolved
# config is printed), without pinning that key's default value.
equilibrium_add_runner_test(NAME runner_config_valid EXIT 0
    ARGS --config "${EQUILIBRIUM_CONFIG_FIXTURES}/valid_partial.json"
    STDOUT [=["seed": 7,.*"p_market":]=])

equilibrium_add_runner_test(NAME runner_config_invalid EXIT 2
    ARGS --config "${EQUILIBRIUM_CONFIG_FIXTURES}/invalid_range.json"
    STDERR [=[config error: run\.steps:]=])

equilibrium_add_runner_test(NAME runner_config_missing_file EXIT 2
    ARGS --config "${EQUILIBRIUM_CONFIG_FIXTURES}/does_not_exist.json"
    STDERR [=[cannot open config file]=])

# Run mode. The output directory of the runs that write files is removed by a setup
# test before every ctest run, because the runner refuses a non-empty directory.
set(EQUILIBRIUM_RUNNER_OUT "${CMAKE_CURRENT_BINARY_DIR}/runner_out")
add_test(NAME runner_out_clean
    COMMAND ${CMAKE_COMMAND} -E rm -rf "${EQUILIBRIUM_RUNNER_OUT}")
set_tests_properties(runner_out_clean PROPERTIES FIXTURES_SETUP runner_out)

equilibrium_add_runner_test(NAME runner_run_small EXIT 0
    ARGS --config "${EQUILIBRIUM_CONFIG_FIXTURES}/one_maker.json" --steps 50
         --out "${EQUILIBRIUM_RUNNER_OUT}/small"
    STDOUT [=[seed 7: Running, 50 steps, [0-9]+ trades]=])
set_tests_properties(runner_run_small PROPERTIES FIXTURES_REQUIRED runner_out)

equilibrium_add_runner_test(NAME runner_run_summary_seeds EXIT 0
    ARGS --config "${EQUILIBRIUM_CONFIG_FIXTURES}/one_maker.json" --steps 50
         --seeds 1..3 --log summary --out "${EQUILIBRIUM_RUNNER_OUT}/summary"
    STDOUT [=[seed 1: Running, 50 steps, [0-9]+ trades.*seed 2: Running.*seed 3: Running]=])
set_tests_properties(runner_run_summary_seeds PROPERTIES FIXTURES_REQUIRED runner_out)

# The fixtures directory exists and is not empty.
equilibrium_add_runner_test(NAME runner_run_out_not_empty EXIT 2
    ARGS --config "${EQUILIBRIUM_CONFIG_FIXTURES}/one_maker.json" --steps 50
         --out "${EQUILIBRIUM_CONFIG_FIXTURES}"
    STDERR [=[output directory is not empty]=])

equilibrium_add_runner_test(NAME runner_run_seed_and_seeds EXIT 2
    ARGS --config "${EQUILIBRIUM_CONFIG_FIXTURES}/one_maker.json" --seed 1 --seeds 1..3
         --out "${EQUILIBRIUM_RUNNER_OUT}/never"
    STDERR [=[--seed and --seeds]=])

equilibrium_add_runner_test(NAME runner_run_steps_zero EXIT 2
    ARGS --config "${EQUILIBRIUM_CONFIG_FIXTURES}/one_maker.json" --steps 0
         --out "${EQUILIBRIUM_RUNNER_OUT}/never"
    STDERR [=[config error: run\.steps]=])

equilibrium_add_runner_test(NAME runner_run_flag_without_out EXIT 2
    ARGS --config "${EQUILIBRIUM_CONFIG_FIXTURES}/one_maker.json" --steps 50
    STDERR [=[--steps requires --out]=])

# Phase 3: a config with an informed and an institutional seat prints back, runs, and a
# full run writes parents.csv (the first parent of the fixture is steps 61..100, seat 3).
equilibrium_add_runner_test(NAME runner_config_traders EXIT 0
    ARGS --config "${EQUILIBRIUM_CONFIG_FIXTURES}/traders.json"
    STDOUT [=["type": "informed_trader".*"type": "institutional_trader"]=])

equilibrium_add_runner_test(NAME runner_run_traders EXIT 0
    ARGS --config "${EQUILIBRIUM_CONFIG_FIXTURES}/traders.json"
         --out "${EQUILIBRIUM_RUNNER_OUT}/traders"
    STDOUT [=[seed 7: Running, 400 steps, [0-9]+ trades]=])
set_tests_properties(runner_run_traders PROPERTIES FIXTURES_REQUIRED runner_out)

add_test(NAME runner_traders_parents_csv
    COMMAND ${CMAKE_COMMAND} -E cat "${EQUILIBRIUM_RUNNER_OUT}/traders/seed_7/parents.csv")
set_tests_properties(runner_traders_parents_csv PROPERTIES
    DEPENDS runner_run_traders
    FIXTURES_REQUIRED runner_out
    PASS_REGULAR_EXPRESSION
        "agent,start_step,end_step,side,parent_qty,filled_qty,filled_notional,arrival_reference,unfilled_qty[\r\n]+3,61,100,(buy|sell),200,")

add_test(NAME runner_traders_run_meta
    COMMAND ${CMAKE_COMMAND} -E cat "${EQUILIBRIUM_RUNNER_OUT}/traders/seed_7/run_meta.json")
set_tests_properties(runner_traders_run_meta PROPERTIES
    DEPENDS runner_run_traders
    FIXTURES_REQUIRED runner_out
    PASS_REGULAR_EXPRESSION
        "\"agent\": 2,[\r\n ]*\"type\": \"informed_trader\"[^]]*\"agent\": 3,[\r\n ]*\"type\": \"institutional_trader\"")

# Phase 4b: a config with a competitive_dealer seat prints back, runs, and run_meta.json
# names its type (the dealers diagnostics object is a later step, ADR-010 s7).
equilibrium_add_runner_test(NAME runner_config_dealer EXIT 0
    ARGS --config "${EQUILIBRIUM_CONFIG_FIXTURES}/dealer.json"
    STDOUT [=["type": "competitive_dealer".*"placement": "join"]=])

equilibrium_add_runner_test(NAME runner_run_dealer EXIT 0
    ARGS --config "${EQUILIBRIUM_CONFIG_FIXTURES}/dealer.json"
         --out "${EQUILIBRIUM_RUNNER_OUT}/dealer"
    STDOUT [=[seed 7: Running, 300 steps, [0-9]+ trades]=])
set_tests_properties(runner_run_dealer PROPERTIES FIXTURES_REQUIRED runner_out)

add_test(NAME runner_dealer_run_meta
    COMMAND ${CMAKE_COMMAND} -E cat "${EQUILIBRIUM_RUNNER_OUT}/dealer/seed_7/run_meta.json")
set_tests_properties(runner_dealer_run_meta PROPERTIES
    DEPENDS runner_run_dealer
    FIXTURES_REQUIRED runner_out
    PASS_REGULAR_EXPRESSION
        "\"agent\": 1,[
 ]*\"type\": \"competitive_dealer\"[^]]*\"agent\": 2,[
 ]*\"type\": \"fixed_spread_maker\"")

# Summary mode runs the same config and writes no parents.csv.
equilibrium_add_runner_test(NAME runner_run_traders_summary EXIT 0
    ARGS --config "${EQUILIBRIUM_CONFIG_FIXTURES}/traders.json" --log summary
         --out "${EQUILIBRIUM_RUNNER_OUT}/traders_summary"
    STDOUT [=[seed 7: Running, 400 steps, [0-9]+ trades]=])
set_tests_properties(runner_run_traders_summary PROPERTIES FIXTURES_REQUIRED runner_out)

# ADR-009 s1 (revision 4): summary.csv is written in both log modes, with edge_fund and
# inventory_fund as the last two columns, and the two files for one config and seed are
# byte-identical. runner_run_traders is the full run, runner_run_traders_summary the summary
# run (same fixture, seed 7).
add_test(NAME runner_traders_full_summary_csv_header
    COMMAND ${CMAKE_COMMAND} -E cat "${EQUILIBRIUM_RUNNER_OUT}/traders/summary.csv")
set_tests_properties(runner_traders_full_summary_csv_header PROPERTIES
    DEPENDS runner_run_traders
    FIXTURES_REQUIRED runner_out
    PASS_REGULAR_EXPRESSION
        "seed,agent,final_inventory,final_cash,final_pnl_mid,final_pnl_fund,max_drawdown_fund,mean_sq_inventory,volume,fills,steps,status,edge_fund,inventory_fund[\r\n]+7,0,")

add_test(NAME runner_summary_csv_same_in_both_log_modes
    COMMAND ${CMAKE_COMMAND} -E compare_files
        "${EQUILIBRIUM_RUNNER_OUT}/traders/summary.csv"
        "${EQUILIBRIUM_RUNNER_OUT}/traders_summary/summary.csv")
set_tests_properties(runner_summary_csv_same_in_both_log_modes PROPERTIES
    DEPENDS "runner_run_traders;runner_run_traders_summary"
    FIXTURES_REQUIRED runner_out)

# The 4c modes (ADR-011 s8), at process level: the wiring, the exit codes and one plumbing
# learn run on seeds 1950-1951. evaluate and deviations run end to end in
# tests/apps/test_modes.cpp, on small seeds through an injected manifest.
equilibrium_add_runner_test(NAME runner_mode_pilot_refuses_plumbing EXIT 2
    ARGS --mode pilot --config "${EQUILIBRIUM_CONFIG_FIXTURES}/dealer.json" --learning-seats 0
         --eta 0 --seeds 1..2 --plumbing --out "${EQUILIBRIUM_RUNNER_OUT}/never"
    STDERR [=[--plumbing]=])

equilibrium_add_runner_test(NAME runner_mode_learn_refuses_first_seed EXIT 2
    ARGS --mode learn --config "${EQUILIBRIUM_CONFIG_FIXTURES}/dealer.json"
         --learn "${EQUILIBRIUM_CONFIG_FIXTURES}/learn_plumbing.json" --episodes 2
         --out "${EQUILIBRIUM_RUNNER_OUT}/never"
    STDERR [=[first_episode_seed = 60000]=])

equilibrium_add_runner_test(NAME runner_mode_evaluate_refuses_seeds EXIT 2
    ARGS --mode evaluate --plumbing --config "${PROJECT_SOURCE_DIR}/configs/phase4c/FF.json"
         --mixes "${PROJECT_SOURCE_DIR}/configs/phase4c/plumbing/FF_mixes_uniform.json"
         --seeds 1..2 --out "${EQUILIBRIUM_RUNNER_OUT}/never"
    STDERR [=[not inside one plumbing interval]=])

equilibrium_add_runner_test(NAME runner_mode_learn_plumbing EXIT 0
    ARGS --mode learn --plumbing --config "${EQUILIBRIUM_CONFIG_FIXTURES}/dealer.json"
         --learn "${EQUILIBRIUM_CONFIG_FIXTURES}/learn_plumbing.json" --episodes 2 --threads 2
         --out "${EQUILIBRIUM_RUNNER_OUT}/learn_plumbing"
    STDOUT [=[learn: 2 of 2 episodes]=])
set_tests_properties(runner_mode_learn_plumbing PROPERTIES FIXTURES_REQUIRED runner_out)

add_test(NAME runner_mode_learn_plumbing_file
    COMMAND ${CMAKE_COMMAND} -E cat "${EQUILIBRIUM_RUNNER_OUT}/learn_plumbing/plumbing.json")
set_tests_properties(runner_mode_learn_plumbing_file PROPERTIES
    DEPENDS runner_mode_learn_plumbing
    FIXTURES_REQUIRED runner_out
    PASS_REGULAR_EXPRESSION "\"profiles\"")

# Core dependency guard: the core must stay buildable for WebAssembly.
set(EQUILIBRIUM_GUARD_SCRIPT "${PROJECT_SOURCE_DIR}/cmake/check_core_deps.cmake")
set(EQUILIBRIUM_GUARD_FIXTURES "${CMAKE_CURRENT_SOURCE_DIR}/fixtures")

add_test(NAME core_dependency_guard
    COMMAND ${CMAKE_COMMAND}
        "-DSCAN_DIRS=${PROJECT_SOURCE_DIR}/core/include;${PROJECT_SOURCE_DIR}/core/src"
        -P "${EQUILIBRIUM_GUARD_SCRIPT}"
)

# equilibrium_add_guard_selftest(NAME <name> DIR <fixture dir> VIOLATION <regex>)
# Proves the guard can fail, and for the right reason: it runs on a fixture that
# breaks one rule and succeeds only if its report matches the regex (EXPECT_VIOLATION
# mode). The regexes pin the file AND the line number, so line counting is tested.
function(equilibrium_add_guard_selftest)
    cmake_parse_arguments(PARSE_ARGV 0 T "" "NAME;DIR;VIOLATION" "")
    if(DEFINED T_UNPARSED_ARGUMENTS OR DEFINED T_KEYWORDS_MISSING_VALUES
            OR NOT DEFINED T_NAME OR NOT DEFINED T_DIR OR NOT DEFINED T_VIOLATION)
        message(FATAL_ERROR "equilibrium_add_guard_selftest: NAME, DIR and VIOLATION are required")
    endif()
    add_test(NAME ${T_NAME}
        COMMAND ${CMAKE_COMMAND}
            "-DSCAN_DIRS=${EQUILIBRIUM_GUARD_FIXTURES}/${T_DIR}"
            "-DEXPECT_VIOLATION=${T_VIOLATION}"
            -P "${EQUILIBRIUM_GUARD_SCRIPT}")
endfunction()

# Hard rule 2: a forbidden #include, reported at its line.
equilibrium_add_guard_selftest(NAME core_dependency_guard_selftest
    DIR dep_guard_bad
    VIOLATION [=[bad_include\.hpp:5: forbidden #include <iostream>]=])

# Hard rule 2: an include matched by a forbidden prefix (the JSON library).
equilibrium_add_guard_selftest(NAME core_dependency_guard_prefix_selftest
    DIR dep_guard_bad
    VIOLATION [=[bad_prefix\.hpp:5: forbidden #include <nlohmann/json\.hpp>]=])

# Hard rule 5: a std:: distribution used in code (line 8), and std::shuffle after a
# closed block comment on the same line (line 15).
equilibrium_add_guard_selftest(NAME core_dependency_guard_tokens_selftest
    DIR dep_guard_bad_tokens
    VIOLATION [=[bad_distribution\.hpp:8: forbidden token 'std::normal_distribution']=])

equilibrium_add_guard_selftest(NAME core_dependency_guard_after_block_comment_selftest
    DIR dep_guard_bad_tokens
    VIOLATION [=[bad_distribution\.hpp:15: forbidden token 'std::shuffle']=])

# One test per further token, each pinned to its line in bad_more_tokens.hpp (after a
# blank line and a multi-line block comment, so line counting through both is tested).
foreach(entry IN ITEMS
        "9|std::generate_canonical|generate_canonical"
        "10|std::sample|sample"
        "11|std::rand|rand"
        "12|std::srand|srand"
        "13|default_random_engine|default_random_engine"
        "14|random_device|random_device")
    string(REPLACE "|" ";" parts "${entry}")
    list(GET parts 0 line)
    list(GET parts 1 token)
    list(GET parts 2 label)
    equilibrium_add_guard_selftest(NAME core_dependency_guard_token_${label}_selftest
        DIR dep_guard_bad_tokens
        VIOLATION "bad_more_tokens\\.hpp:${line}: forbidden token '${token}'")
endforeach()

# A file that is not .hpp or .cpp is reported by name, not skipped.
foreach(extension IN ITEMS h inl cc)
    equilibrium_add_guard_selftest(NAME core_dependency_guard_extension_${extension}_selftest
        DIR dep_guard_bad_ext
        VIOLATION "bad_ext\\.${extension}: unexpected file extension '\\.${extension}'")
endforeach()

# A scan that saw no file must fail, with its own message and exit code 1 (a crash
# for another reason cannot pass). The directory is created empty in the build tree
# (git does not track empty directories).
set(EQUILIBRIUM_EMPTY_SCAN_DIR "${CMAKE_CURRENT_BINARY_DIR}/dep_guard_empty")
file(REMOVE_RECURSE "${EQUILIBRIUM_EMPTY_SCAN_DIR}")
file(MAKE_DIRECTORY "${EQUILIBRIUM_EMPTY_SCAN_DIR}")
equilibrium_add_expect_test(NAME core_dependency_guard_zero_files_selftest
    COMMAND "${CMAKE_COMMAND}" EXIT 1
    ARGS "-DSCAN_DIRS=${EQUILIBRIUM_EMPTY_SCAN_DIR}" -P "${EQUILIBRIUM_GUARD_SCRIPT}"
    STDERR [=[check_core_deps: 0 files scanned]=])

# ...and the same for a SCAN_DIRS that does not exist.
equilibrium_add_expect_test(NAME core_dependency_guard_missing_dir_selftest
    COMMAND "${CMAKE_COMMAND}" EXIT 1
    ARGS "-DSCAN_DIRS=${EQUILIBRIUM_EMPTY_SCAN_DIR}/does_not_exist" -P "${EQUILIBRIUM_GUARD_SCRIPT}"
    STDERR [=[check_core_deps: not a directory]=])

# Allowlist: a standard header that is not on ALLOWED_STD_HEADERS (line 5, <sstream>),
# a C header in .h form (line 6), and quoted includes that are neither equilibrium/
# nor a file beside the includer (line 7 of the .hpp, line 4 of the .cpp).
equilibrium_add_guard_selftest(NAME core_dependency_guard_allowlist_sstream_selftest
    DIR dep_guard_bad_allowlist
    VIOLATION [=[bad_headers\.hpp:5: #include <sstream> is not on the allowlist]=])

equilibrium_add_guard_selftest(NAME core_dependency_guard_allowlist_c_header_selftest
    DIR dep_guard_bad_allowlist
    VIOLATION [=[bad_headers\.hpp:6: #include <stdlib\.h> is not on the allowlist]=])

equilibrium_add_guard_selftest(NAME core_dependency_guard_quoted_path_selftest
    DIR dep_guard_bad_allowlist
    VIOLATION [=[bad_headers\.hpp:7: #include "other/thing\.hpp" is not an equilibrium/ header or a file beside this one]=])

equilibrium_add_guard_selftest(NAME core_dependency_guard_quoted_missing_selftest
    DIR dep_guard_bad_allowlist
    VIOLATION [=[bad_quoted\.cpp:4: #include "nothere\.hpp" is not an equilibrium/ header or a file beside this one]=])

# Hard rule 3: agents/ may not include the engine, step sink, ledger, or (outside
# informed_trader.*) the fundamental oracle. bad_includes.hpp lines 4-7.
foreach(entry IN ITEMS "4|engine" "5|step_sink" "6|ledger" "7|fundamental_oracle")
    string(REPLACE "|" ";" parts "${entry}")
    list(GET parts 0 line)
    list(GET parts 1 header)
    equilibrium_add_guard_selftest(NAME core_dependency_guard_agents_include_${header}_selftest
        DIR dep_guard_bad_agents
        VIOLATION "bad_includes[.]hpp:${line}: agents/ file may not include \"equilibrium/${header}[.]hpp\" [(]hard rule 3[)]")
endforeach()

# The header that exposes the oracle (informed_trader.hpp) is no more allowed than the
# oracle itself in any other agents/ file: bad_includes.hpp line 9.
equilibrium_add_guard_selftest(NAME core_dependency_guard_agents_include_informed_trader_selftest
    DIR dep_guard_bad_agents
    VIOLATION [=[bad_includes[.]hpp:9: agents/ file may not include "equilibrium/agents/informed_trader[.]hpp" [(]hard rule 3[)]]=])

# agents/ may not name a seed or stream: bad_tokens.hpp lines 6-10, and line 11 is a
# token after a closed block comment.
foreach(entry IN ITEMS
        "6|forStream" "7|deriveSeed" "8|Stream::" "9|RunConfig" "10|run.seed")
    string(REPLACE "|" ";" parts "${entry}")
    list(GET parts 0 line)
    list(GET parts 1 token)
    string(REGEX REPLACE "[^A-Za-z0-9]" "_" label "${token}")
    string(REPLACE "." "[.]" pattern "${token}")
    equilibrium_add_guard_selftest(NAME core_dependency_guard_agents_token_${label}_selftest
        DIR dep_guard_bad_agents
        VIOLATION "bad_tokens[.]hpp:${line}: agents/ file uses forbidden token '${pattern}'")
endforeach()

equilibrium_add_guard_selftest(NAME core_dependency_guard_agents_token_after_comment_selftest
    DIR dep_guard_bad_agents
    VIOLATION [=[bad_tokens\.hpp:11: agents/ file uses forbidden token 'forStream']=])

# Hard rule 3 (ADR-010): dealer/ may not include the market, oracle, step sink or
# engine. bad_includes.hpp lines 4-7.
foreach(entry IN ITEMS "4|market" "5|fundamental_oracle" "6|step_sink" "7|engine")
    string(REPLACE "|" ";" parts "${entry}")
    list(GET parts 0 line)
    list(GET parts 1 header)
    equilibrium_add_guard_selftest(NAME core_dependency_guard_dealer_include_${header}_selftest
        DIR dep_guard_bad_dealer
        VIOLATION "bad_includes[.]hpp:${line}: dealer/ file may not include \"equilibrium/${header}[.]hpp\" [(]hard rule 3[)]")
endforeach()

# dealer/ gets the same allowlist as agents/: noise_flow.hpp and ledger.hpp are rejected
# too (bad_includes.hpp lines 9-10), and the seed/stream tokens (bad_tokens.hpp 6-8).
foreach(entry IN ITEMS "9|noise_flow" "10|ledger")
    string(REPLACE "|" ";" parts "${entry}")
    list(GET parts 0 line)
    list(GET parts 1 header)
    equilibrium_add_guard_selftest(NAME core_dependency_guard_dealer_include_${header}_selftest
        DIR dep_guard_bad_dealer
        VIOLATION "bad_includes[.]hpp:${line}: dealer/ file may not include \"equilibrium/${header}[.]hpp\" [(]hard rule 3[)]")
endforeach()

foreach(entry IN ITEMS "6|forStream" "7|RunConfig" "8|run.seed")
    string(REPLACE "|" ";" parts "${entry}")
    list(GET parts 0 line)
    list(GET parts 1 token)
    string(REGEX REPLACE "[^A-Za-z0-9]" "_" label "${token}")
    string(REPLACE "." "[.]" pattern "${token}")
    equilibrium_add_guard_selftest(NAME core_dependency_guard_dealer_token_${label}_selftest
        DIR dep_guard_bad_dealer
        VIOLATION "bad_tokens[.]hpp:${line}: dealer/ file uses forbidden token '${pattern}'")
endforeach()

# learn/ is on neither allowlist (ADR-011 s8): an agents/ or a dealer/ file that includes it is
# refused.
equilibrium_add_guard_selftest(NAME core_dependency_guard_agents_include_learn_selftest
    DIR dep_guard_bad_learn_agents
    VIOLATION [=[learn_include[.]hpp:4: agents/ file may not include "equilibrium/learn/regret_learner[.]hpp" [(]hard rule 3[)]]=])

equilibrium_add_guard_selftest(NAME core_dependency_guard_dealer_include_learn_selftest
    DIR dep_guard_bad_learn_dealer
    VIOLATION [=[learn_include[.]hpp:4: dealer/ file may not include "equilibrium/learn/strategy_grid[.]hpp" [(]hard rule 3[)]]=])

# A bare sibling include is resolved to equilibrium/<dir>/<file> before the agents/ and dealer/
# allowlists are applied.
equilibrium_add_guard_selftest(NAME core_dependency_guard_agents_sibling_selftest
    DIR dep_guard_bad_sibling
    VIOLATION [=[fixed_spread_maker[.]hpp:4: agents/ file may not include "equilibrium/agents/informed_trader[.]hpp"]=])

equilibrium_add_guard_selftest(NAME core_dependency_guard_dealer_sibling_learn_selftest
    DIR dep_guard_bad_sibling
    VIOLATION [=[uses_learner[.]hpp:4: dealer/ file may not include "equilibrium/dealer/learn/regret_learner[.]hpp"]=])

# An include the guard cannot parse is refused.
equilibrium_add_guard_selftest(NAME core_dependency_guard_macro_include_selftest
    DIR dep_guard_bad_macro
    VIOLATION [=[macro_include[.]hpp:5: #include that the guard cannot parse]=])

# Hard rule 5: spaced spellings, and the <random> engines, each pinned to its line.
foreach(entry IN ITEMS
        "spaced|5|std::normal_distribution"
        "spaced|6|std::shuffle"
        "engines|5|mt19937"
        "engines|6|mt19937_64"
        "engines|7|minstd_rand"
        "engines|8|minstd_rand0"
        "engines|9|ranlux24_base"
        "engines|10|ranlux48"
        "engines|11|knuth_b"
        "engines|12|linear_congruential_engine"
        "engines|13|seed_seq"
        "engines|14|mt19937"
        "equilibrium/rng|6|mt19937")
    string(REPLACE "|" ";" parts "${entry}")
    list(GET parts 0 file)
    list(GET parts 1 line)
    list(GET parts 2 token)
    string(REGEX REPLACE "[^A-Za-z0-9]" "_" label "${file}_${line}")
    equilibrium_add_guard_selftest(NAME core_dependency_guard_random_${label}_selftest
        DIR dep_guard_bad_random
        VIOLATION "${file}[.]hpp:${line}: forbidden token '${token}'")
endforeach()

# The expected VIOLATION is matched against the violations only: "std::shuffle" is in the
# report's introduction but in no violation of dep_guard_bad, so the self-test must fail.
equilibrium_add_expect_test(NAME core_dependency_guard_introduction_selftest
    COMMAND "${CMAKE_COMMAND}" EXIT 1
    ARGS "-DSCAN_DIRS=${EQUILIBRIUM_GUARD_FIXTURES}/dep_guard_bad"
         "-DEXPECT_VIOLATION=std::shuffle" -P "${EQUILIBRIUM_GUARD_SCRIPT}"
    STDERR [=[self-test: expected a violation matching]=])

add_test(NAME core_dependency_guard_dealer_ok
    COMMAND ${CMAKE_COMMAND}
        "-DSCAN_DIRS=${EQUILIBRIUM_GUARD_FIXTURES}/dep_guard_good_dealer"
        -P "${EQUILIBRIUM_GUARD_SCRIPT}"
)

# Allowed agents/ includes, tokens only in comments, agents rules not applied outside
# agents/, and a bare quoted include of a file that exists beside the includer.
add_test(NAME core_dependency_guard_agents_ok
    COMMAND ${CMAKE_COMMAND}
        "-DSCAN_DIRS=${EQUILIBRIUM_GUARD_FIXTURES}/dep_guard_good_agents"
        -P "${EQUILIBRIUM_GUARD_SCRIPT}"
)

# ...but not the same names inside comments, an #include <random>, nor longer names
# such as std::random_access_iterator_tag.
add_test(NAME core_dependency_guard_comments_ok
    COMMAND ${CMAKE_COMMAND}
        "-DSCAN_DIRS=${EQUILIBRIUM_GUARD_FIXTURES}/dep_guard_good"
        -P "${EQUILIBRIUM_GUARD_SCRIPT}"
)
