#pragma once
// Fixture for the core dependency guard (hard rule 5). Not compiled.
// The guard must reject the std:: distribution used below, at line 8.

#include <random>

inline double draw(std::mt19937_64& engine) {
    std::normal_distribution<double> dist(0.0, 1.0);
    return dist(engine);
}

// Violation AFTER a closed block comment on the same line (line 15): the guard
// must scan the code that follows the comment.
inline void afterComment(std::vector<int>& v, std::mt19937_64& g) {
    /* x */ std::shuffle(v.begin(), v.end(), g);
}
