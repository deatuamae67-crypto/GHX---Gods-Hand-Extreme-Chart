#pragma once
#include "ghx/strict_envelope.hpp"
#include <cstdint>
#include <functional>
#include <iosfwd>

namespace ghx::research {
// Consume exactly one GHXS v10 transport from a binary stream. The callback
// receives ephemeral chunks of the projected body only after its complete
// SHA-256 binding has passed. This does not verify individual chart records.
// Scratch storage for the projection can grow to max_body_bytes.
V10TransportHeader read_v10_transport(
    std::istream& source, std::uint64_t max_input_bytes, std::uint64_t max_body_bytes,
    const std::function<void(std::string_view)>& consume);
}
