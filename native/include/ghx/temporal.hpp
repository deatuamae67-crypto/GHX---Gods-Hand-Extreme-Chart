#pragma once
#include "ghx/reader.hpp"
#include <memory>
#include <stdexcept>

namespace ghx {
// Valid JSON numbers may exceed the index's bounded decimal arithmetic.
struct TemporalLimit : std::runtime_error {
    using std::runtime_error::runtime_error;
};
// Exact min start, max start, max endpoint for a raw record block.
std::array<std::string,3> temporal_bounds(std::string_view raw);
void validate_temporal_bounds(const std::array<std::string,3>& bounds);
void compare_temporal_bounds(const std::array<std::string,3>& expected,const std::array<std::string,3>& actual);
struct StreamingOptions {
    std::uint64_t max_notes = default_note_budget;
    std::size_t cache_bytes = 32u << 20;
    std::size_t index_bytes = 64u << 20;
    bool trust_embedded_index = false; // opt-in, not full validation
    unsigned workers = 2; // bounded to 1..4
};
enum class QueryMode { starts, overlaps };
struct HierarchyStats { std::uint64_t nodes=0,pages=0,blocks=0,notes=0; };
// Optional authenticated-by-hash auxiliary index; GHX wire revisions unchanged.
void build_hierarchy(const std::filesystem::path& archive,const std::filesystem::path& index,
                     std::uint64_t budget=default_note_budget);
void verify_hierarchy(const std::filesystem::path& archive,const std::filesystem::path& index,
                      std::uint64_t budget=default_note_budget);
// Fast path requires a previously verified immutable archive/index pair.
HierarchyStats query_hierarchy(const std::filesystem::path& archive,const std::filesystem::path& index,
                               std::string_view begin,std::string_view end,const NoteVisitor& visitor,
                               std::uint64_t budget=default_note_budget,QueryMode mode=QueryMode::starts);
// Single-file GHXH envelope: exact GHX prefix, GHXI bytes, 24-byte trailer.
void embed_hierarchy(const std::filesystem::path& archive,const std::filesystem::path& output,
                     std::uint64_t budget=default_note_budget);
void verify_embedded_hierarchy(const std::filesystem::path& path,std::uint64_t budget=default_note_budget);
void extract_embedded_archive(const std::filesystem::path& path,const std::filesystem::path& output,
                              std::uint64_t budget=default_note_budget);
HierarchyStats query_embedded_hierarchy(const std::filesystem::path& path,std::string_view begin,
                                        std::string_view end,const NoteVisitor& visitor,
                                        std::uint64_t budget=default_note_budget,QueryMode mode=QueryMode::starts);
struct StreamingStats {
    std::uint64_t hits=0, misses=0, decoded_blocks=0, evictions=0;
    std::size_t cached_bytes=0, cached_blocks=0;
    std::uint64_t query_records=0; // rows scanned by completed range queries after cache lookup
    std::size_t page_summaries=0; // zero if no summary or budget fallback
    std::size_t ordinal_index_bytes=0; // included in index_bytes, zero if unavailable
};
class TemporalReader {
public:
    // Builds and validates an in-memory index by scanning every original
    // record once. The archive must remain immutable for this object's life.
    explicit TemporalReader(const std::filesystem::path&, StreamingOptions = {});
    // Verify a flat revision 2 archive and visit its raw record blocks in
    // order without a second decode. Views expire after each callback.
    // The full count and index are guaranteed only on successful return.
    static std::uint64_t verify_indexed_records(const std::filesystem::path&,
                                               const std::function<void(std::string_view)>&,
                                               std::uint64_t budget=default_note_budget);
    ~TemporalReader();
    TemporalReader(const TemporalReader&) = delete;
    TemporalReader& operator=(const TemporalReader&) = delete;
    bool fully_verified() const noexcept;
    std::uint64_t notes() const noexcept; // declared count when not fully verified
    std::size_t blocks() const noexcept;
    // Zero-based physical order, independent of timestamp order. Requires
    // full validation and spare index_bytes. Throws if unavailable, out of
    // range or the visitor is empty. A miss can require one block decode.
    bool has_ordinal_index() const noexcept;
    void visit_note(std::uint64_t ordinal,const NoteVisitor& visitor);
    // Concurrent queries and prefetch share synchronized cache access.
    // Callbacks run on the calling thread, outside the cache lock.
    // Exact decimal timestamp comparison, [begin,end), archive order.
    // Includes duplicates and unsorted notes; overlaps includes active positive sustains.
    std::uint64_t query(std::string_view begin, std::string_view end,
                        const NoteVisitor& visitor = {},
                        std::uint64_t budget = default_note_budget,
                        QueryMode mode = QueryMode::starts);
    // Explicit, synchronous look-ahead: up to max_blocks candidates,
    // decoded concurrently in bounded batches. No persistent background task.
    void prefetch(std::string_view begin, std::string_view end,
                  std::size_t max_blocks = 4, QueryMode mode = QueryMode::starts);
    StreamingStats stats() const noexcept;
    void clear_cache() noexcept;
private:
    struct Impl;
    std::unique_ptr<Impl> impl_;
};
}
