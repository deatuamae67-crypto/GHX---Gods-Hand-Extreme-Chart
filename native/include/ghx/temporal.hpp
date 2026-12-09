#pragma once
#include "ghx/reader.hpp"
#include <memory>

namespace ghx {
struct StreamingOptions {
    std::uint64_t max_notes = default_note_budget;
    std::size_t cache_bytes = 32u << 20;
    std::size_t index_bytes = 64u << 20;
    unsigned workers = 2; // bounded to 1..4
};
struct StreamingStats {
    std::uint64_t hits=0, misses=0, decoded_blocks=0, evictions=0;
    std::size_t cached_bytes=0, cached_blocks=0;
};
class TemporalReader {
public:
    // Builds and validates an in-memory index by scanning every original
    // record once. The archive must remain immutable for this object's life.
    explicit TemporalReader(const std::filesystem::path&, StreamingOptions = {});
    ~TemporalReader();
    TemporalReader(const TemporalReader&) = delete;
    TemporalReader& operator=(const TemporalReader&) = delete;
    std::uint64_t notes() const noexcept;
    std::size_t blocks() const noexcept;
    // Exact decimal timestamp comparison, [begin,end), archive order.
    // Includes duplicates and unsorted notes; no sustain-overlap semantics.
    std::uint64_t query(std::string_view begin, std::string_view end,
                        const NoteVisitor& visitor = {},
                        std::uint64_t budget = default_note_budget);
    // Explicit, synchronous look-ahead: up to max_blocks candidates,
    // decoded concurrently in bounded batches. No persistent background task.
    void prefetch(std::string_view begin, std::string_view end,
                  std::size_t max_blocks = 4);
    StreamingStats stats() const noexcept;
    void clear_cache() noexcept;
private:
    struct Impl;
    std::unique_ptr<Impl> impl_;
};
}
