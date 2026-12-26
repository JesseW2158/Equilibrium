# The library behind the browser demo (ADR-013), built natively too so Catch2 tests it.
add_library(equilibrium_web STATIC
    src/demo_data.cpp
    src/live_session.cpp
    src/demo_api.cpp
)
target_include_directories(equilibrium_web PUBLIC include)
target_link_libraries(equilibrium_web
    PUBLIC equilibrium_core
    PRIVATE equilibrium_io nlohmann_json::nlohmann_json equilibrium_warnings
)

if(EMSCRIPTEN)
    # equilibrium.mjs and equilibrium.wasm. No eval (the page's Content-Security-Policy) and
    # no filesystem.
    add_executable(equilibrium src/bindings.cpp)
    set_target_properties(equilibrium PROPERTIES SUFFIX ".mjs")
    target_link_libraries(equilibrium PRIVATE equilibrium_web equilibrium_warnings)
    target_link_options(equilibrium PRIVATE
        --no-entry
        -sMODULARIZE=1
        -sEXPORT_ES6=1
        -sENVIRONMENT=web,worker,node
        -sALLOW_MEMORY_GROWTH=1
        -sDYNAMIC_EXECUTION=0
        -sFILESYSTEM=0
        -sEXPORTED_FUNCTIONS=_eq_load,_eq_start,_eq_advance,_eq_follow,_eq_run_market,_malloc,_free
        -sEXPORTED_RUNTIME_METHODS=UTF8ToString,stringToNewUTF8
    )
endif()
