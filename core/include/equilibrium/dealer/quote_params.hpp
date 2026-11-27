#pragma once
// The learner's choice of quote (ADR-010 s2, s4): placement against the best rival, a skew
// multiplier s on kappa, and a floor multiplier f on the adverse-selection floor.

namespace equilibrium {

// Where the quote sits against the best rival price, before the shift: Improve is one tick
// inside (d = +1), Join is at the rival price (d = 0), Behind is one tick outside (d = -1).
enum class Placement { Improve, Join, Behind };

[[nodiscard]] constexpr int placementOffset(Placement placement) noexcept {
    switch (placement) {
        case Placement::Improve:
            return 1;
        case Placement::Join:
            return 0;
        case Placement::Behind:
            return -1;
    }
    return 0;
}

struct QuoteParams {
    Placement placement = Placement::Join;
    double skew_multiplier = 1.0;   // s: kappa = s * gamma * sigma^2 * h
    double floor_multiplier = 1.0;  // f: w = max(f * a, 0.5)
};

}  // namespace equilibrium
