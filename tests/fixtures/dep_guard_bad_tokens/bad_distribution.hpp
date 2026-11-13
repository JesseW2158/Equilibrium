#pragma once
// Fixture for the core dependency guard (hard rule 5). Not compiled.
// The guard must reject the std:: distribution used below, at line 8.

#include <random>

inline double draw(std::mt19937_64& engine) {
    std::normal_distribution<double> dist(0.0, 1.0);
    return dist(engine);
}
