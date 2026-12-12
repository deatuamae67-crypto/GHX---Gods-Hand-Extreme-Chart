#pragma once
#include <cstdint>
#include <istream>
#include <string_view>

namespace ghx::research {
// Experimental framing only; prefix and index still require authentication.
struct CompactOrdinalExtent {
    std::uint64_t prefix, index, trailer;
};
CompactOrdinalExtent parse_compact_trailer(std::string_view tail,std::uint64_t size);
CompactOrdinalExtent read_compact_trailer(std::istream& stream,std::uint64_t size);
}
