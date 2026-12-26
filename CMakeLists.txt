cmake_minimum_required(VERSION 3.25)

project(Equilibrium VERSION 0.1.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

# MinGW: link the runtime statically so binaries do not load a mismatched
# libstdc++-6.dll from another toolchain earlier on PATH (Git for Windows'
# mingw64 versus a separate g++ install).
if(MINGW)
    add_link_options(-static)
endif()

option(EQUILIBRIUM_BUILD_TESTS "Build the Catch2 tests and register them with CTest" ON)
# Core only: equilibrium_core and the smoke program; no io, runner, tests, nlohmann/json
# or Catch2. This is the WebAssembly build.
option(EQUILIBRIUM_CORE_ONLY "Build only equilibrium_core and the core_smoke program" OFF)
if(EQUILIBRIUM_CORE_ONLY)
    set(EQUILIBRIUM_BUILD_TESTS OFF CACHE BOOL "" FORCE)
endif()

# The library behind the browser demo and, under Emscripten, its module (ADR-013): core,
# io and web only.
option(EQUILIBRIUM_WEB "Build only equilibrium_core, equilibrium_io and web/" OFF)
if(EQUILIBRIUM_WEB)
    set(EQUILIBRIUM_BUILD_TESTS OFF CACHE BOOL "" FORCE)
endif()

include(cmake/warnings.cmake)
include(cmake/dependencies.cmake)

if(EQUILIBRIUM_BUILD_TESTS)
    enable_testing()
endif()

add_subdirectory(core)

if(NOT EQUILIBRIUM_CORE_ONLY)
    add_subdirectory(io)
    add_subdirectory(web)
endif()

if(NOT EQUILIBRIUM_WEB)
    add_subdirectory(apps/core_smoke)
    if(NOT EQUILIBRIUM_CORE_ONLY)
        add_subdirectory(apps/runner)
        add_subdirectory(apps/dealer_tools)
    endif()
endif()

if(EQUILIBRIUM_BUILD_TESTS)
    add_subdirectory(tests)
endif()
