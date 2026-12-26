#include "seed_manifest.hpp"

#include <nlohmann/json.hpp>

#include <algorithm>
#include <fstream>
#include <iterator>
#include <limits>
#include <span>
#include <utility>

namespace equilibrium::runner {

namespace {

using Json = nlohmann::json;

constexpr std::array<std::string_view, kSeedModes> kModeNames{
    "learn", "plumbing", "pilot", "shadow", "evaluate", "deviations"};
constexpr std::array<std::string_view, 3> kTopKeys{"reserved", "test_from", "modes"};
constexpr std::string_view kTestInterval = "test_interval";

// "" if `value` is an object with exactly `keys`, and at most `optional` besides.
std::string checkKeys(const Json& value, const std::string& name,
                      std::span<const std::string_view> keys, std::string_view optional = {}) {
    if (!value.is_object()) {
        return name + ": not an object";
    }
    for (const std::string_view key : keys) {
        if (!value.contains(std::string(key))) {
            return name + ": missing key " + std::string(key);
        }
    }
    for (const auto& item : value.items()) {
        if (std::ranges::find(keys, std::string_view(item.key())) == keys.end() &&
            (optional.empty() || item.key() != optional)) {
            return name + ": unknown key " + item.key();
        }
    }
    return "";
}

// "" if `value` is a list of disjoint [lo, hi] pairs, which are appended to `out`.
std::string parseIntervals(const Json& value, const std::string& name,
                           std::vector<SeedInterval>& out) {
    if (!value.is_array()) {
        return name + ": not an array";
    }
    for (const Json& pair : value) {
        if (!pair.is_array() || pair.size() != 2 || !pair[0].is_number_unsigned() ||
            !pair[1].is_number_unsigned()) {
            return name + ": each interval must be [lo, hi], two non-negative integers";
        }
        const SeedInterval interval{pair[0].get<std::uint64_t>(), pair[1].get<std::uint64_t>()};
        if (interval.lo > interval.hi) {
            return name + ": an interval has lo > hi";
        }
        for (const SeedInterval& other : out) {
            if (interval.lo <= other.hi && other.lo <= interval.hi) {
                return name + ": overlapping intervals";
            }
        }
        out.push_back(interval);
    }
    return "";
}

std::string parseInto(const Json& document, SeedManifest& out) {
    if (std::string error = checkKeys(document, "seed manifest", kTopKeys, kTestInterval);
        !error.empty()) {
        return error;
    }
    const Json& test_from = document.at("test_from");
    if (!test_from.is_number_unsigned()) {
        return "test_from: not a non-negative integer";
    }
    out.test_from = test_from.get<std::uint64_t>();
    if (std::string error = parseIntervals(document.at("reserved"), "reserved", out.reserved);
        !error.empty()) {
        return error;
    }
    const Json& modes = document.at("modes");
    if (std::string error = checkKeys(modes, "modes", kModeNames); !error.empty()) {
        return error;
    }
    for (std::size_t i = 0; i < kSeedModes; ++i) {
        const std::string name(kModeNames[i]);
        if (std::string error = parseIntervals(modes.at(name), "modes." + name, out.modes[i]);
            !error.empty()) {
            return error;
        }
    }
    if (const std::string name(kTestInterval); document.contains(name)) {
        std::vector<SeedInterval> interval;
        if (std::string error = parseIntervals(Json::array({document.at(name)}), name, interval);
            !error.empty()) {
            return error;
        }
        if (interval.front().lo < out.test_from) {
            return name + ": starts before test_from";
        }
        out.test_interval = interval.front();
    }
    return "";
}

std::string rangeText(std::uint64_t lo, std::uint64_t hi) {
    return std::to_string(lo) + ".." + std::to_string(hi);
}

}  // namespace

SeedManifestResult parseSeedManifest(std::string_view text) {
    const Json document = Json::parse(text.begin(), text.end(), nullptr, false);
    if (document.is_discarded()) {
        return {std::nullopt, "seed manifest: not valid JSON"};
    }
    SeedManifest manifest;
    if (std::string error = parseInto(document, manifest); !error.empty()) {
        return {std::nullopt, std::move(error)};
    }
    manifest.text = std::string(text);
    return {std::move(manifest), ""};
}

SeedManifestResult loadSeedManifest(const std::string& path) {
    std::ifstream in(path, std::ios::binary);
    if (!in) {
        return {std::nullopt, "seed manifest: cannot read " + path};
    }
    const std::string text{std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>()};
    if (in.bad()) {
        return {std::nullopt, "seed manifest: cannot read " + path};
    }
    return parseSeedManifest(text);
}

std::string_view defaultSeedManifestPath() noexcept {
    return EQUILIBRIUM_SEED_MANIFEST_PATH;
}

std::string checkSeedRange(const SeedManifest& manifest, SeedMode mode, std::uint64_t first,
                           std::uint64_t count) {
    const auto index = static_cast<std::size_t>(mode);
    const std::string name(kModeNames[index]);
    if (count == 0) {
        return "empty seed range";
    }
    if (count - 1 > std::numeric_limits<std::uint64_t>::max() - first) {
        return "seed range overflows";
    }
    const std::uint64_t last = first + (count - 1);
    const std::string seeds = "seeds " + rangeText(first, last);
    if (last >= manifest.test_from) {
        const auto& open = manifest.test_interval;
        if (mode == SeedMode::Evaluate && open && open->lo <= first && last <= open->hi) {
            return "";
        }
        return seeds + " include test seeds (>= " + std::to_string(manifest.test_from) + ")";
    }
    if (mode != SeedMode::Evaluate && mode != SeedMode::Deviations) {
        for (const SeedInterval& block : manifest.reserved) {
            if (first <= block.hi && block.lo <= last) {
                return seeds + " touch the reserved block " + rangeText(block.lo, block.hi);
            }
        }
    }
    std::string allowed;
    for (const SeedInterval& interval : manifest.modes[index]) {
        if (interval.lo <= first && last <= interval.hi) {
            return "";
        }
        allowed += " " + rangeText(interval.lo, interval.hi);
    }
    return seeds + " are not inside one " + name + " interval (allowed:" + allowed + ")";
}

}  // namespace equilibrium::runner
