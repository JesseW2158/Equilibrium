# Dealer measurement tools (ADR-010 s4, s6). They read the files of a --log full run and
# run no simulation, except `shadow` (shadow.cpp), which runs the simulation.
add_library(dealer_tools_lib STATIC measure.cpp shadow.cpp)
target_include_directories(dealer_tools_lib PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(dealer_tools_lib
    PUBLIC equilibrium_core
    PRIVATE equilibrium_io runner_output nlohmann_json::nlohmann_json equilibrium_warnings
)

add_executable(dealer_tools main.cpp)
target_link_libraries(dealer_tools PRIVATE dealer_tools_lib equilibrium_warnings)
