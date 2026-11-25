# Third-party dependencies, pinned. SYSTEM keeps their headers out of our
# warning flags.
include(FetchContent)

# The core-only (WebAssembly) build needs none of these.
if(EQUILIBRIUM_CORE_ONLY)
    return()
endif()

# nlohmann/json 3.12.0, release tarball (json.tar.xz), hash pinned.
FetchContent_Declare(nlohmann_json
    URL https://github.com/nlohmann/json/releases/download/v3.12.0/json.tar.xz
    URL_HASH SHA256=42f6e95cad6ec532fd372391373363b62a14af6d771056dbfc86160e6dfff7aa
    SYSTEM
)
set(JSON_BuildTests OFF CACHE INTERNAL "")
set(JSON_Install OFF CACHE INTERNAL "")
FetchContent_MakeAvailable(nlohmann_json)

if(EQUILIBRIUM_BUILD_TESTS)
    FetchContent_Declare(Catch2
        GIT_REPOSITORY https://github.com/catchorg/Catch2.git
        GIT_TAG v3.8.1
        GIT_SHALLOW TRUE
        SYSTEM
    )
    FetchContent_MakeAvailable(Catch2)
    # catch_discover_tests() lives in Catch2's extras directory.
    list(APPEND CMAKE_MODULE_PATH "${catch2_SOURCE_DIR}/extras")
endif()
