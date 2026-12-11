#pragma once
#include <string>
#include <string_view>
#include <cstddef>

namespace ghx::research {
// Tag 40 development production codec; exact binary symbols.
// Empty encode result means the block does not have exactly two keys.
std::string encode_binary_entropy(std::string_view raw);
std::string decode_binary_entropy(std::string_view payload,std::size_t expected);
}
