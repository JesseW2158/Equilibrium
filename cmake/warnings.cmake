# Warnings as errors for our own targets. Link this INTERFACE target PRIVATE
# into each of our targets; third-party code never sees these flags.
add_library(equilibrium_warnings INTERFACE)

if(MSVC)
    target_compile_options(equilibrium_warnings INTERFACE
        /W4 /WX /permissive- /EHsc /utf-8)
else()
    target_compile_options(equilibrium_warnings INTERFACE
        -Wall -Wextra -Wpedantic -Wconversion -Wshadow -Werror)
endif()
