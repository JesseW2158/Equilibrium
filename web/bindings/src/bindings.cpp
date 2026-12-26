// The WebAssembly module's five exports (ADR-013), one per DemoApi member. A returned string
// is valid until the next call of any of them.

#include <cstdint>
#include <string>
#include <utility>

#include "equilibrium_web/demo_api.hpp"

namespace {

equilibrium::web::DemoApi api;
std::string reply;

const char* keep(std::string text) {
    reply = std::move(text);
    return reply.c_str();
}

const char* orEmpty(const char* text) {
    return text == nullptr ? "" : text;
}

}  // namespace

extern "C" {

const char* eq_load(const char* data_json) {
    return keep(api.load(orEmpty(data_json)));
}

const char* eq_start(const char* request_json) {
    return keep(api.start(orEmpty(request_json)));
}

const char* eq_advance(std::int32_t steps) {
    return keep(api.advance(steps));
}

const char* eq_follow(std::uint32_t agent) {
    return keep(api.follow(agent));
}

const char* eq_run_market(const char* request_json) {
    return keep(api.runMarket(orEmpty(request_json)));
}

}  // extern "C"
