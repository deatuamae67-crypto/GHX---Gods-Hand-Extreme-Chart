#pragma once
#include <cstddef>
#include <string>
#include <string_view>
namespace ghx::research {
// Exact inverse of the GHXS v10 metadata syntax transform and v8 key
// tokenization. Both stages enforce canonical encodings and caller limits.
std::string expand_v10_syntax(std::string_view wire,std::size_t limit);
std::string expand_v10_metadata(std::string_view wire,std::size_t limit);
// Rebuild the hash-free GHE6 frame header only. The returned dictionary and
// page stream are still filtered/unverified and MUST be passed to the
// remaining inverse transforms and independent record verifier.
std::string expand_v10_frame(std::string_view wire,bool paired);
}
