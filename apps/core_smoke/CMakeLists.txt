# Links only equilibrium_core: runs natively and, in the core-only build, under
# Emscripten + Node (spec 7, Phase 2).
add_executable(core_smoke main.cpp)
target_link_libraries(core_smoke PRIVATE equilibrium_core equilibrium_warnings)

if(EMSCRIPTEN)
    target_link_options(core_smoke PRIVATE -sALLOW_MEMORY_GROWTH=1)
endif()

if(EQUILIBRIUM_BUILD_TESTS)
    add_test(NAME core_smoke COMMAND core_smoke)
    set_tests_properties(core_smoke PROPERTIES PASS_REGULAR_EXPRESSION "core_smoke: OK")
endif()
