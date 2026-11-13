# Warnings as errors for our own targets. Link this INTERFACE target PRIVATE
# into each of our targets; third-party code never sees these flags.
add_library(equilibrium_warnings INTERFACE)

if(MSVC)
    target_compile_options(equilibrium_warnings INTERFACE
        /W4 /WX /permissive- /EHsc /utf-8)
else()
    # -Wsign-conversion is spelt out: in C++ GCC's -Wconversion does not include it
    # (Clang's does), and a signed/unsigned slip in index or size arithmetic is
    # exactly the bug it finds.
    target_compile_options(equilibrium_warnings INTERFACE
        -Wall -Wextra -Wpedantic -Wconversion -Wsign-conversion -Wshadow -Werror)
endif()
