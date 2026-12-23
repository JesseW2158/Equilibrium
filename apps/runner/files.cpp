#include "files.hpp"

#include <iterator>
#include <ostream>

#include "equilibrium_io/config_json.hpp"

namespace equilibrium::runner {

bool readTextFile(const std::filesystem::path& path, std::string& out) {
    std::ifstream in(path, std::ios::binary);
    if (!in) {
        return false;
    }
    out.assign(std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>());
    return !in.bad();
}

bool openForWrite(std::ofstream& file, const std::filesystem::path& path, std::ostream& err) {
    file.open(path, std::ios::binary | std::ios::out | std::ios::trunc);
    if (!file) {
        err << "runner: cannot open for writing: " << path.string() << '\n';
        return false;
    }
    return true;
}

bool closeChecked(std::ofstream& file, const std::filesystem::path& path, std::ostream& err) {
    file.flush();
    const bool good_before_close = file.good();
    file.close();
    if (!good_before_close || file.fail()) {
        err << "runner: error writing " << path.string() << '\n';
        return false;
    }
    return true;
}

bool writeTextFile(const std::filesystem::path& path, const std::string& text, std::ostream& err) {
    std::ofstream file;
    if (!openForWrite(file, path, err)) {
        return false;
    }
    file << text;
    return closeChecked(file, path, err);
}

bool loadConfig(const std::string& path, Config& config, std::ostream& err) {
    std::ifstream in(path, std::ios::binary);
    if (!in) {
        err << "runner: cannot open config file: " << path << '\n';
        return false;
    }
    const std::string text{std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>()};
    if (in.bad()) {
        err << "runner: error reading config file: " << path << '\n';
        return false;
    }

    const auto parsed = io::parseConfig(text);
    if (!parsed.errors.empty() || !parsed.config.has_value()) {
        for (const auto& error : parsed.errors) {
            err << "config error: " << error.field << ": " << error.message << '\n';
        }
        return false;
    }
    config = *parsed.config;
    return true;
}

bool validateOrReport(const Config& config, std::ostream& err) {
    const auto errors = validate(config);
    for (const auto& error : errors) {
        err << "config error: " << error.field << ": " << error.message << '\n';
    }
    return errors.empty();
}

}  // namespace equilibrium::runner
