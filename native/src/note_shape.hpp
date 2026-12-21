#pragma once
#include <cstddef>
#include <string>
#include <string_view>

namespace ghx::detail {
// Invalid input throws. The result distinguishes the compact note
// recognizer from the general parser for deterministic regression tests.
bool validate_shape(std::string_view);
// integer_rows is the number of records actually formatted from three
// range-checked integers in section zero. Zero requires a full row scan.
std::string decode_for_reader(unsigned codec,std::string_view data,
                              std::size_t expected,std::size_t& integer_rows);
}
