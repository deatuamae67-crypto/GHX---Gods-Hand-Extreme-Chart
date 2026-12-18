#pragma once
#include <string_view>

namespace ghx::detail {
// Invalid input throws. The result distinguishes the compact triplet
// recognizer from the general parser for deterministic regression tests.
bool validate_shape(std::string_view);
}
