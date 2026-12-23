#pragma once
// Fixture for the core dependency guard (hard rule 5): <random> engines. Not compiled.

inline void f() {
    std::mt19937 a;
    std::mt19937_64 b{42};
    std::minstd_rand c;
    std :: minstd_rand0 d;
    std::ranlux24_base e;
    std::ranlux48 f;
    std::knuth_b g;
    std::linear_congruential_engine<unsigned, 1, 1, 7> h;
    std::seed_seq i{1, 2};
    using namespace std; mt19937 j;
}
