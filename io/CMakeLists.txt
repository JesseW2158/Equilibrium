add_library(equilibrium_io STATIC
    src/config_json.cpp
    src/learn_json.cpp
)
target_include_directories(equilibrium_io PUBLIC include)
target_link_libraries(equilibrium_io
    PUBLIC equilibrium_core
    PRIVATE nlohmann_json::nlohmann_json equilibrium_warnings
)
