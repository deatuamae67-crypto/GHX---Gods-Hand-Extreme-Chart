#pragma once
#include "ghx/codec.hpp"
namespace ghx {
enum class CompressionProfile { fast, balanced, maximum, absolute };
struct EncodedBlock { unsigned codec; std::string payload; };
// Exact byte encoding of a canonical record stream. Noncanonical JSON
// spellings can fall back to unfiltered byte compression.
EncodedBlock encode_block(std::string_view raw, CompressionProfile profile);
}
