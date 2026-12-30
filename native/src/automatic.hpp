#pragma once
#include "ghx/encoder.hpp"

namespace ghx::detail {
// A flat writer can compare both offset tables when an ID 8 or 24 frame shrinks.
EncodedBlock automatic_block(std::string_view raw, std::string* prior = nullptr);
// Exact fixed-point spelling, only when it fits in the original token.
std::string plain_bound(std::string_view token);
}
