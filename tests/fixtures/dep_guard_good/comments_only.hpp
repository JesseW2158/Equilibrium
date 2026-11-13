#pragma once
// Fixture for the core dependency guard (hard rule 5). Not compiled.
// The forbidden names below appear only in comments, so the guard must pass:
// we do not use std::shuffle or std::uniform_int_distribution, nor random_device.

#include <random>

/* A block comment may also mention std::normal_distribution and
   std::ranges::shuffle across several lines without tripping the guard. */

inline unsigned long long draw(std::mt19937_64& engine) {
    return engine();  // not a std::exponential_distribution
}

// Longer std:: names that merely start like a forbidden one must pass.
using Tag = std::random_access_iterator_tag;
template <typename R>
concept Indexable = std::ranges::random_access_range<R>;
