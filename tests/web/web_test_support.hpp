#pragma once
// Repo files for the web tests.

#include <catch2/catch_test_macros.hpp>

#include <filesystem>
#include <string>

#include "../apps/temp_dir.hpp"

namespace web_test {

inline const std::filesystem::path kRepo =
    std::filesystem::path{EQUILIBRIUM_REPO_CONFIGS_DIR}.parent_path();

inline std::string repoFile(const std::string& relative) {
    const std::string text = equilibrium::test::slurp(kRepo / relative);
    REQUIRE_FALSE(text.empty());
    return text;
}

inline std::string dataText() {
    return repoFile("web/data/strategies.json");
}

}  // namespace web_test
