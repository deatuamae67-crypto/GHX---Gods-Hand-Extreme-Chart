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

struct V10ProjectionLimits {
    std::uint64_t wire_bytes, body_bytes, max_notes, max_frames;
    std::size_t metadata_bytes, metadata_nodes;
};
struct V10Projection {
    V10TransportHeader transport;
    std::string chart_json;
    std::uint64_t notes, frames;
};
struct V10ProjectedIds {
    // GHE6 only. Positive-width, little-endian IDs in row order, without
    // page headers. For ranked streams the values still refer to ranks.
    unsigned keys{}, width{}, stride{};
    bool ranked{};
    std::string packed;
};
struct V10ProjectedFrame {
    std::uint64_t index, first, rows, raw_bytes;
    bool dense;
    // Expanded header followed by the still-filtered dictionary and ID data.
    // The string view is valid only for the duration of this call.
    std::string_view filtered;
    V10ProjectedIds ids;
};
using V10FrameVisitor = std::function<void(const V10Projection&, const V10ProjectedFrame&)>;

// Check binding, metadata, frame geometry and GHE6 IDs before replay.
// Without a visitor the second pass is skipped. Individual record verification
// is a separate step, required before gameplay or publishing an archive.
V10Projection read_v10_projection(std::istream&, const V10ProjectionLimits&,
                                  const V10FrameVisitor& visitor = {});
}
