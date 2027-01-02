#pragma once
#include "ghx/encoder.hpp"

namespace ghx::detail {
// The flat writer uses the same boundary to restore short timestamp packets.
inline constexpr unsigned short_rows = 4096;
// Return the prior packet so a flat writer can price the resulting offset tables.
// Only the flat writer knows when there are no other frames in the file.
EncodedBlock automatic_block(std::string_view raw, std::string* prior = nullptr, bool single_block = false);
// Exact fixed-point spelling, only when it fits in the original token.
std::string plain_bound(std::string_view token);
}
