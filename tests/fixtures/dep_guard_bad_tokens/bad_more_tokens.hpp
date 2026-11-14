#pragma once
// Fixture for the core dependency guard (hard rule 5). Not compiled.
// One forbidden token per line; the self-tests pin the line numbers, which also
// checks that line counting survives blank lines and a multi-line block comment.

/* A multi-line block comment
   mentioning std::sample( is ignored */
inline void f() {
    std::generate_canonical<double, 53>(g);
    std::sample(a, b, 3, g);
    std::rand();
    std::srand(1);
    std::default_random_engine e;
    std::random_device rd;
}
