#pragma once
// The runner's file helpers, shared by the plain run mode and the 4c modes. Messages go to
// `err`.

#include <filesystem>
#include <fstream>
#include <iosfwd>
#include <string>

#include "equilibrium/config.hpp"

namespace equilibrium::runner {

// The whole file, byte for byte; false if it cannot be opened or read.
[[nodiscard]] bool readTextFile(const std::filesystem::path& path, std::string& out);

// Opens (binary, truncating); false with a message.
[[nodiscard]] bool openForWrite(std::ofstream& file, const std::filesystem::path& path,
                                std::ostream& err);

// Flushes and closes; false (with a message) if the stream went bad at any point.
[[nodiscard]] bool closeChecked(std::ofstream& file, const std::filesystem::path& path,
                                std::ostream& err);

[[nodiscard]] bool writeTextFile(const std::filesystem::path& path, const std::string& text,
                                 std::ostream& err);

// Reads and parses a config file; prints the errors and returns false on failure. Does not
// call validate().
[[nodiscard]] bool loadConfig(const std::string& path, Config& config, std::ostream& err);

// Prints validate()'s problems; true if there were none.
[[nodiscard]] bool validateOrReport(const Config& config, std::ostream& err);

}  // namespace equilibrium::runner
