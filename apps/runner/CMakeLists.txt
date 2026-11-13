add_library(runner_cli STATIC cli.cpp)
target_include_directories(runner_cli PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(runner_cli PRIVATE equilibrium_warnings)

add_executable(runner main.cpp)
target_compile_definitions(runner PRIVATE EQUILIBRIUM_VERSION="${PROJECT_VERSION}")
target_link_libraries(runner PRIVATE runner_cli equilibrium_io equilibrium_core equilibrium_warnings)
