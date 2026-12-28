#pragma once
#include "ghx/encoder.hpp"

namespace ghx::detail {
// A flat writer can compare both offset tables when the ID 8 frame shrinks.
EncodedBlock automatic_block(std::string_view raw, std::string* prior = nullptr);
}
