#pragma once
#include <array>
#include "ghx/codec.hpp"
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <functional>
#include <fstream>
#include <memory>
#include <string>
#include <string_view>
#include <vector>

namespace ghx {
struct NoteRecord {
    std::uint32_t section;
    // Exact decoded JSON array, valid only during the callback.
    std::string_view json;
};
// Validate a single JSON note array without numeric rounding.
void validate_note_json(std::string_view);
// Validate object syntax and unique keys with a caller-provided node cap.
std::vector<bool> chart_section_layout(std::string_view, std::size_t max_nodes);
void validate_json_object(std::string_view, std::size_t max_nodes);
struct EditOperation {
    enum class Kind { insert, erase, replace };
    Kind kind;
    std::uint64_t index;
    std::uint32_t section=0;
    std::string note;
};
// Strict original-ordinal JSON plan; maximum 8 MiB / 100000 operations.
std::vector<EditOperation> parse_edit_plan(std::string_view);
using NoteVisitor = std::function<void(const NoteRecord&)>;
inline constexpr std::uint64_t default_note_budget = 10000000;
class Reader {
public:
    // trust_directory skips global directory hashing; only for immutable, previously verified archives.
    explicit Reader(const std::filesystem::path& path,bool trust_directory=false,
                    std::uint64_t logical_size=0);
    Reader(const Reader&) = delete;
    Reader& operator=(const Reader&) = delete;
    unsigned revision() const noexcept { return wire_revision_; }
    unsigned base_revision() const noexcept { return revision_; }
    std::uint64_t directory_offset() const noexcept { return directory_; }
    std::size_t directory_group_width() const noexcept { return group_width_; }
    // Canonical 56-byte page entry regardless of directory representation.
    std::string directory_entry(std::size_t page);
    const std::vector<std::array<std::string,3>>& temporal_index() const noexcept { return temporal_; }
    std::uint64_t declared_notes() const noexcept { return total_; }
    std::size_t blocks() const noexcept { return revision_>=3?paged_blocks_:offsets_.size(); }
    bool indexed() const noexcept { return revision_==2 || (revision_>=3 && paged_indexed_); }
    // Returns a copy, independent of the page cache lifetime.
    std::array<std::string,3> block_bounds(std::size_t index);
    std::size_t directory_pages() const noexcept { return page_count_; }
    std::size_t directory_page_rows() const noexcept { return page_rows_; }
    std::uint64_t sections() const noexcept { return revision_>=6?section_count_:section_notes_.size(); }
    std::uint64_t section_pages() const noexcept { return section_pages_; }
    std::size_t section_page_rows() const noexcept { return section_rows_; }
    bool section_has_notes(std::uint64_t index);
    // Exact decoded JSON array of section skeletons; revision 6/7 only.
    // Returns a copy independent of the cache lifetime.
    std::string section_page_json(std::uint64_t page);
    void validate_sections();
    // Exact root chart value, including original numeric and escape spelling.
    std::string chart_json() const;
    // Physical compact block and authenticated section page bytes.
    // These are not a substitute for full record validation.
    // Header only: no payload read or decode. Useful for bounded ordinal lookup.
    struct BlockHeader {unsigned codec; std::uint64_t count,payload_offset; std::size_t raw_size,stored_size; std::string checksum;};
    BlockHeader block_header(std::size_t index,std::uint64_t budget=default_note_budget);
    std::string physical_block_bytes(std::size_t index);
    std::string compact_block_bytes(std::size_t index);
    const ModelBank& model_bank() const noexcept { return models_; }
    struct StoredSectionPage { std::string bytes; std::size_t raw_size; };
    StoredSectionPage stored_section_page(std::uint64_t page);
    // For revision 6/7 this is the root manifest, not the full chart.
    const std::string& manifest_json() const noexcept { return manifest_; }
    // Visit one block, checking its hash, framing and records. Does not
    // establish integrity of other blocks or the declared global count.
    std::uint64_t visit_block(std::size_t index, const NoteVisitor& visitor = {},
                              std::uint64_t budget = default_note_budget);
    // The immutable raw records survive the next read and Reader destruction.
    // Carries the same integrity guarantees and budget as visit_block.
    struct ValidatedBlock {
        std::shared_ptr<const std::string> bytes;
        std::uint64_t count;
    };
    ValidatedBlock validated_block(std::size_t index,std::uint64_t budget = default_note_budget);
    // Also enforce section ordering across successive blocks. Initialize
    // previous_section to zero and keep it across calls in physical order.
    ValidatedBlock validated_block_in_order(std::size_t index,std::uint64_t budget,
                                            std::uint64_t& previous_section);
    // Verify every block and the global count/order. Streaming callbacks are
    // not transactional: a later error can invalidate the whole operation.
    std::uint64_t visit_all(const NoteVisitor& visitor = {},
                            std::uint64_t budget = default_note_budget);
    // Bounded parallel decoding/shape validation; ordered callbacks on caller thread.
    // byte_budget charges compressed and expanded buffers, not codec scratch memory.
    std::uint64_t visit_all_parallel(const NoteVisitor& visitor = {},
        std::uint64_t budget = default_note_budget,unsigned workers=4,
        std::size_t byte_budget=64u<<20);
private:
    struct Frame {
        unsigned codec;
        std::uint64_t count;
        std::size_t raw_size;
        std::string checksum,packed;
    };
    Frame read_frame(std::size_t index,std::uint64_t budget);
    std::uint64_t visit_ordered_block(std::size_t index,const NoteVisitor& visitor,
                                      std::uint64_t budget,std::uint64_t& previous_section);
    std::ifstream file_;
    unsigned revision_ = 1,wire_revision_=1;
    std::vector<std::array<std::string,3>> temporal_;
    std::uint64_t manifest_offset_ = 0, total_ = 0;
    std::string manifest_;
    std::vector<std::uint64_t> offsets_;
    std::vector<bool> section_notes_;
    struct PageRow { std::uint64_t offset; std::array<std::string,3> bounds; };
    std::vector<PageRow> page_cache_;
    std::size_t paged_blocks_=0,page_rows_=0,page_count_=0,cached_page_=static_cast<std::size_t>(-1);
    std::uint64_t directory_=0,directory_end_=0;
    std::size_t group_width_=0,group_count_=0,cached_group_=static_cast<std::size_t>(-1);
    std::vector<std::string> group_cache_;
    void load_group(std::size_t group);
    bool paged_indexed_=false,trusted_directory_=false;
    ModelBank models_{};
    unsigned decoded_codec_=0;
    std::size_t decoded_size_=0;
    std::string decoded_packed_;
    std::shared_ptr<const std::string> decoded_window_;
    std::uint64_t section_count_=0,section_pages_=0,section_start_=0,section_directory_=0;
    std::size_t section_rows_=0;
    std::uint64_t cached_section_page_=static_cast<std::uint64_t>(-1);
    std::vector<bool> section_page_notes_;
    std::string section_page_json_;
    void load_section_page(std::uint64_t page);
    void load_page(std::size_t page);
    std::uint64_t block_offset(std::size_t index);
};
}
