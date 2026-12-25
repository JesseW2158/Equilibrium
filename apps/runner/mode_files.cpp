#include "mode_files.hpp"

#include <nlohmann/json.hpp>

#include <cmath>
#include <initializer_list>

#include "equilibrium/learn/strategy_grid.hpp"
#include "mode_json.hpp"

namespace equilibrium::runner {

namespace {

using Json = nlohmann::json;
using OrderedJson = nlohmann::ordered_json;

OrderedJson clipsJson(const ClipCounts& clips) {
    OrderedJson j = OrderedJson::object();
    j["evaluations"] = clips.evaluations;
    j["clipped_high"] = clips.clipped_high;
    j["clipped_low"] = clips.clipped_low;
    return j;
}

// A list of non-negative integers.
bool readIndexList(const Json& value, std::vector<std::size_t>& out) {
    if (!value.is_array()) {
        return false;
    }
    out.clear();
    for (const Json& element : value) {
        if (!element.is_number_unsigned()) {
            return false;
        }
        out.push_back(element.get<std::size_t>());
    }
    return true;
}

// "" and `out`, or the first key that is missing or of the wrong type.
std::string readProvenance(const Json& j, Provenance& out) {
    for (const char* key : {"learning_seats", "config_hash", "learn_hash", "learning_seed",
                            "scale", "estimator", "episodes_requested", "git_commit"}) {
        if (!j.contains(key)) {
            return std::string("missing key ") + key;
        }
    }
    if (!readIndexList(j["learning_seats"], out.learning_seats) || out.learning_seats.empty()) {
        return "learning_seats: not a non-empty list of seat indices";
    }
    for (const char* key : {"config_hash", "learn_hash", "estimator", "git_commit"}) {
        if (!j[key].is_string()) {
            return std::string(key) + ": not a string";
        }
    }
    if (!j["learning_seed"].is_number_unsigned()) {
        return "learning_seed: not a non-negative integer";
    }
    if (!j["scale"].is_number()) {
        return "scale: not a number";
    }
    if (!j["episodes_requested"].is_number_unsigned()) {
        return "episodes_requested: not a non-negative integer";
    }
    out.synthetic = false;
    if (j.contains("synthetic")) {
        if (!j["synthetic"].is_boolean()) {
            return "synthetic: not true or false";
        }
        out.synthetic = j["synthetic"].get<bool>();
    }
    out.config_hash = j["config_hash"].get<std::string>();
    out.learn_hash = j["learn_hash"].get<std::string>();
    out.learning_seed = j["learning_seed"].get<std::uint64_t>();
    out.scale = j["scale"].get<double>();
    out.estimator = j["estimator"].get<std::string>();
    out.episodes_requested = j["episodes_requested"].get<std::int64_t>();
    out.git_commit = j["git_commit"].get<std::string>();
    return "";
}

// Weights: finite, not negative, a positive finite sum. Normalized here, once.
bool readMix(const Json& value, std::vector<double>& out) {
    if (!value.is_array() || value.size() != kNumStrategies) {
        return false;
    }
    out.clear();
    double sum = 0.0;
    for (const Json& element : value) {
        if (!element.is_number()) {
            return false;
        }
        const double weight = element.get<double>();
        if (!std::isfinite(weight) || weight < 0.0) {
            return false;
        }
        out.push_back(weight);
        sum += weight;
    }
    if (!std::isfinite(sum) || sum <= 0.0) {
        return false;
    }
    for (double& weight : out) {
        weight /= sum;
    }
    return true;
}

Json parseText(std::string_view text) {
    return Json::parse(text.begin(), text.end(), nullptr, /*allow_exceptions=*/false);
}

}  // namespace

void writeProvenance(OrderedJson& out, const Provenance& p) {
    out["learning_seats"] = p.learning_seats;
    out["config_hash"] = p.config_hash;
    out["learn_hash"] = p.learn_hash;
    out["learning_seed"] = p.learning_seed;
    out["scale"] = p.scale;
    out["estimator"] = p.estimator;
    out["episodes_requested"] = p.episodes_requested;
    out["git_commit"] = p.git_commit;
    if (p.synthetic) {
        out["synthetic"] = true;
    }
}

OrderedJson integrityJson(const EngineStats& stats) {
    OrderedJson j = OrderedJson::object();
    j["maker_marketable"] = stats.maker_marketable;
    j["rejected_orders"] = stats.rejected_orders;
    j["rejected_cancels"] = stats.rejected_cancels;
    return j;
}

std::string episodesHeaderLine(const Provenance& provenance) {
    OrderedJson j = OrderedJson::object();
    writeProvenance(j, provenance);
    return j.dump() + '\n';
}

std::string episodeLine(const EpisodeRecord& r) {
    OrderedJson j = OrderedJson::object();
    j["episode"] = r.episode;
    j["seed"] = r.seed;
    j["profile"] = r.profile;
    j["u"] = r.u;
    j["u_other"] = r.u_other;
    j["mixes"] = r.mixes;
    j["clips"] = clipsJson(r.clips);
    j["integrity"] = integrityJson(r.integrity);
    j["conserved"] = r.conserved;
    j["voided"] = r.voided;
    return j.dump() + '\n';
}

std::string finalJson(const Provenance& provenance, const FinalState& state) {
    OrderedJson j = OrderedJson::object();
    writeProvenance(j, provenance);
    j["complete"] = state.complete;
    j["episodes_run"] = state.episodes_run;
    j["average_mixes"] = state.average_mixes;
    j["played_frequencies"] = state.played_frequencies;
    j["cumulative_regrets"] = state.cumulative_regrets;
    j["clips"] = clipsJson(state.clips);
    j["voided_episodes"] = state.voided_episodes;
    j["reproduce_failures"] = state.reproduce_failures;
    return j.dump(2) + '\n';
}

std::string parseMixesFile(std::string_view text, MixesFile& out) {
    const Json j = parseText(text);
    if (j.is_discarded() || !j.is_object()) {
        return "the mixes file is not a JSON object (truncated or incomplete)";
    }
    if (!j.contains("complete") || j["complete"] != true) {
        return "the mixes file is incomplete: it does not carry complete = true";
    }
    if (std::string error = readProvenance(j, out.provenance); !error.empty()) {
        return "the mixes file: " + error;
    }
    const std::size_t n = out.provenance.learning_seats.size();
    if (!j.contains("average_mixes") || !j["average_mixes"].is_array() ||
        j["average_mixes"].size() != n) {
        return "the mixes file: average_mixes needs one mix per learning seat";
    }
    out.mixes.assign(n, {});
    for (std::size_t i = 0; i < n; ++i) {
        if (!readMix(j["average_mixes"][i], out.mixes[i])) {
            return "the mixes file: average_mixes[" + std::to_string(i) +
                   "] needs 12 finite weights >= 0 with a positive finite sum";
        }
    }
    return "";
}

std::string parseEpisodesFile(std::string_view text, EpisodesFile& out) {
    out = EpisodesFile{};
    std::size_t lines = 0;  // episode lines, the header not counted
    bool have_header = false;
    while (!text.empty()) {
        const std::size_t end = text.find('\n');
        const std::string_view line = text.substr(0, end);
        text.remove_prefix(end == std::string_view::npos ? text.size() : end + 1);
        const std::string where = have_header
                                      ? "the episodes file, episode line " + std::to_string(lines)
                                      : "the episodes file, header line";
        const Json j = parseText(line);
        if (j.is_discarded() || !j.is_object()) {
            return where + ": not a JSON object, so the file is incomplete";
        }
        if (!have_header) {
            if (std::string error = readProvenance(j, out.provenance); !error.empty()) {
                return where + ": " + error;
            }
            have_header = true;
            continue;
        }
        std::vector<std::size_t> profile;
        if (!j.contains("profile") || !readIndexList(j["profile"], profile) ||
            profile.size() != out.provenance.learning_seats.size()) {
            return where + ": profile needs one strategy per learning seat";
        }
        for (const std::size_t k : profile) {
            if (k >= kNumStrategies) {
                return where + ": profile names a strategy above 11";
            }
        }
        if (!j.contains("voided") || !j["voided"].is_boolean()) {
            return where + ": voided is missing or not true or false";
        }
        if (!j["voided"].get<bool>()) {
            out.episodes.push_back(lines);
            out.profiles.push_back(std::move(profile));
        }
        ++lines;
    }
    if (!have_header) {
        return "the episodes file is empty, so incomplete";
    }
    if (lines != static_cast<std::uint64_t>(out.provenance.episodes_requested)) {
        return "the episodes file is incomplete or has extra lines: " + std::to_string(lines) +
               " episode lines, its header requests " +
               std::to_string(out.provenance.episodes_requested);
    }
    return "";
}

}  // namespace equilibrium::runner
