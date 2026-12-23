add_library(runner_cli STATIC cli.cpp)
target_include_directories(runner_cli PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(runner_cli PRIVATE equilibrium_warnings)

# The CSV sink, summary rows and run_meta.json writer (std::ostream in, text out), and the
# loader of the seed manifest.
add_library(runner_output STATIC output.cpp dealer_export.cpp seed_manifest.cpp)
target_include_directories(runner_output PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
# A compile definition, not a flag: the runner and dealer_tools read the source tree's file.
target_compile_definitions(runner_output PRIVATE
    EQUILIBRIUM_SEED_MANIFEST_PATH="${PROJECT_SOURCE_DIR}/configs/seeds.json")
target_link_libraries(runner_output
    PUBLIC equilibrium_core
    PRIVATE equilibrium_io nlohmann_json::nlohmann_json equilibrium_warnings
)

# The 4c modes (ADR-011 s8), the runner's per-seed file writing and its one thread pool.
# Threads are linked here, never to the core or io.
find_package(Threads REQUIRED)
add_library(runner_modes STATIC
    files.cpp run_seed.cpp quote_log.cpp parallel.cpp mode_files.cpp modes.cpp)
target_include_directories(runner_modes PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(runner_modes
    PUBLIC runner_cli runner_output equilibrium_core
    PRIVATE equilibrium_io nlohmann_json::nlohmann_json Threads::Threads equilibrium_warnings
)

# The commit the runner is built from. The target is always out of date (it has no
# output the build system can see besides the BYPRODUCT), so it runs on every build
# and the script rewrites the header only when the content changed.
set(EQUILIBRIUM_GIT_INFO_DIR "${CMAKE_CURRENT_BINARY_DIR}/generated")
set(EQUILIBRIUM_GIT_INFO_HEADER "${EQUILIBRIUM_GIT_INFO_DIR}/git_info.hpp")
add_custom_target(runner_git_info
    COMMAND ${CMAKE_COMMAND} -E make_directory "${EQUILIBRIUM_GIT_INFO_DIR}"
    COMMAND ${CMAKE_COMMAND}
        "-DSOURCE_DIR=${PROJECT_SOURCE_DIR}"
        "-DOUTPUT=${EQUILIBRIUM_GIT_INFO_HEADER}"
        -P "${PROJECT_SOURCE_DIR}/cmake/git_info.cmake"
    BYPRODUCTS "${EQUILIBRIUM_GIT_INFO_HEADER}"
    COMMENT "Recording the git commit"
    VERBATIM
)

add_executable(runner main.cpp)
add_dependencies(runner runner_git_info)
target_include_directories(runner PRIVATE "${EQUILIBRIUM_GIT_INFO_DIR}")
target_compile_definitions(runner PRIVATE
    EQUILIBRIUM_VERSION="${PROJECT_VERSION}"
    # The source tree's file, not a flag: evaluate and deviations need it (ADR-011 s7).
    EQUILIBRIUM_THRESHOLDS_PATH="${PROJECT_SOURCE_DIR}/.10x/sanity/phase-4c-thresholds.md")
target_link_libraries(runner PRIVATE
    runner_modes runner_cli runner_output equilibrium_io equilibrium_core equilibrium_warnings)
