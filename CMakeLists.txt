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

include(cmake/warnings.cmake)
include(cmake/dependencies.cmake)

add_subdirectory(core)
add_subdirectory(io)
add_subdirectory(apps/runner)

if(EQUILIBRIUM_BUILD_TESTS)
    enable_testing()
    add_subdirectory(tests)
endif()
