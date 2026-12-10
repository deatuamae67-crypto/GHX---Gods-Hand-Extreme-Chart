#pragma once
#include "ghx/encoder.hpp"
#include "ghx/reader.hpp"
#include <memory>
#include <ostream>
#include <vector>
namespace ghx {
struct WriterOptions {
    CompressionProfile profile=CompressionProfile::balanced;
    std::size_t block_size=1u<<20;
    unsigned workers=1;
    bool indexed=false;
    std::uint64_t max_notes=default_note_budget;
    bool compressed_manifest=false;
    std::size_t page_rows=0; // zero: flat revision 1/2; 1..4096: revision 3
    bool adaptive_blocks=false;
    bool compact_blocks=false; // revision 4, requires page_rows>0
    std::size_t section_rows=0; // revision 6, requires compact_blocks and page_rows
    std::shared_ptr<const ModelBank> models; // explicit immutable bank: revisions 5/7
    std::size_t directory_groups=0; // 0 or 16/64/256; compact paged revision 8
    bool reuse_identical_blocks=true; // encoder-only, exact byte comparison
    // Internal checkpoint hook; fixed windows, single worker, no model bank.
    std::function<EncodedBlock(std::string_view,std::uint64_t)> checkpoint_encoder;
    // Whole-window hooks run only on the writer thread, in input order.
    std::function<std::vector<std::string>(std::string_view,std::uint64_t)> checkpoint_recover;
    std::function<void(std::string_view,std::uint64_t,const std::vector<std::string>&)> checkpoint_commit;
};
// Writes to a fresh binary stream. Caller owns publication/rollback and must
// discard output on failure. finish() takes a Psych JSON skeleton (empty
// sectionNotes arrays); append() takes one explicit JSON array per note.
struct EditResult {
    std::uint64_t source_notes=0,actual_notes=0,copied_blocks=0,rewritten_source_blocks=0,new_blocks=0;
    std::array<unsigned char,32> record_sha256{};
};
struct SavedPageRow {std::uint64_t offset;std::array<std::string,3> bounds;};
SavedPageRow parse_saved_page_row(std::string_view,bool indexed);
struct SavedPage {std::string stored,entry;};
SavedPage encode_saved_block_page(const std::vector<SavedPageRow>&,bool indexed,std::uint64_t position);
SavedPage encode_saved_section_page(const std::vector<std::string>&,std::uint64_t position);
struct SavedPageFiles {
    std::filesystem::path workspace;
    std::uint64_t block_pages=0,block_entries=0,section_pages=0,section_entries=0;
    std::uint64_t block_pending=0,sections=0;
};
class Writer {
public:
    explicit Writer(std::ostream&, WriterOptions={});
    ~Writer();
    Writer(const Writer&)=delete;
    Writer& operator=(const Writer&)=delete;
    void append(std::uint32_t section, std::string_view note);
    // Revision 6: one section skeleton in ordinal order, after its notes.
    void append_section(std::uint32_t section,std::string_view skeleton);
    std::uint64_t finish(std::string_view skeleton);
    // Adopt a verified, complete ordinary physical prefix and its row log.
    // Requires a fresh paged writer; caller must independently verify output.
    void adopt_prefix(std::istream& prefix,std::istream& rows,std::uint64_t prefix_bytes,
                      std::uint64_t row_bytes,std::uint64_t notes,std::uint64_t blocks,const SavedPageFiles* pages=nullptr);
private:
    friend EditResult write_edited_archive(Reader&,std::ostream&,const std::vector<EditOperation>&,WriterOptions);
    struct Impl;
    std::unique_ptr<Impl> impl_;
};
class StageIndex;
std::string stage_skeleton(StageIndex&,Writer&,std::size_t section_rows,const NoteVisitor&,
                           const std::function<void(std::uint32_t,std::string_view)>&,std::uint64_t completed_sections=0);
// Convert a Psych JSON source incrementally to a new GHX path. Destination
// must not exist. Validates the completed temporary file before publication.
std::uint64_t pack_json(const std::filesystem::path&, const std::filesystem::path&, WriterOptions={});
// Encode one indexed staging chunk from explicit <II>+JSON records.
// The two outputs are temporary streams, not complete archives.
struct PrefixChunkResult {std::uint64_t notes=0,blocks=0,bytes=0;};
using PrefixFrameVisitor=std::function<void(std::string_view row,std::string_view frame)>;
// One caller, fixed settings; worker threads are retained between chunks.
class PrefixChunkEncoder {
public:
    explicit PrefixChunkEncoder(WriterOptions={},bool persistent_workers=true);
    ~PrefixChunkEncoder();
    PrefixChunkEncoder(const PrefixChunkEncoder&)=delete;
    PrefixChunkEncoder& operator=(const PrefixChunkEncoder&)=delete;
    PrefixChunkResult encode(std::istream&,std::ostream& frames,std::ostream& rows,
                             std::uint64_t note_budget,const PrefixFrameVisitor& visitor={});
private:
    struct Impl;std::unique_ptr<Impl> impl_;
};
PrefixChunkResult encode_prefix_chunk(std::istream&,std::ostream& frames,std::ostream& rows,WriterOptions={},const PrefixFrameVisitor& visitor={});
struct ResumeResult {std::uint64_t notes=0,reused_blocks=0,new_blocks=0;bool paused=false,repaired_tail=false;};
ResumeResult resume_pack_json(const std::filesystem::path&,const std::filesystem::path&,
                             const std::filesystem::path& journal,WriterOptions={},std::uint64_t stop_after=0,
                             const std::filesystem::path& stage={});
// Source metadata, revision and model bank are preserved; only affected blocks are recompressed.
EditResult write_edited_archive(Reader&,std::ostream&,const std::vector<EditOperation>&,WriterOptions);
EditResult edit_archive(const std::filesystem::path&,const std::filesystem::path&,
                        const std::filesystem::path& plan,WriterOptions={});
struct TrainingResult {
    std::uint64_t notes;
    std::uintmax_t source_bytes,candidate_bytes,bytes;
    unsigned revision;
};
// Train on verified baseline blocks, then compare complete validated archives.
TrainingResult pack_trained_json(const std::filesystem::path&,const std::filesystem::path&,
                                 WriterOptions={},bool force=false);
// Write an archive-trained candidate from revision 4/6, preserving block
// boundaries and compressed section pages. Caller validates and publishes.
std::uint64_t write_trained_archive(Reader&,std::ostream&,std::uint64_t max_notes);
TrainingResult train_archive(const std::filesystem::path&,const std::filesystem::path&,
                             std::uint64_t max_notes=default_note_budget,bool force=false);
struct GroupResult {std::uint64_t notes;std::uintmax_t source_bytes,bytes;int width;std::vector<std::pair<std::size_t,std::uintmax_t>> candidates;};
void write_grouped_archive(Reader&,const std::filesystem::path&,std::ostream&,std::size_t width);
GroupResult reframe_groups(const std::filesystem::path&,const std::filesystem::path&,std::vector<std::size_t> widths={16,64,256},std::uint64_t max_notes=default_note_budget,bool force=false);
struct OptimizationResult {
    std::uint64_t notes;
    std::size_t block_size;
    std::uintmax_t bytes;
    std::size_t page_rows=0;
    unsigned revision=0;
    bool compressed_manifest=false;
    bool adaptive=false;
    std::size_t section_rows=0;
    std::uint64_t candidates=0;
    std::size_t directory_groups=0;
    unsigned base_revision=0;
};
// Compare full validated archives at a finite set of block targets.
OptimizationResult optimize_json(const std::filesystem::path&, const std::filesystem::path&,
                                 WriterOptions, std::vector<std::size_t> block_sizes,
                                 std::vector<std::size_t> page_targets={},bool compare_segments=false,bool compare_headers=false,
                                 std::vector<std::size_t> section_targets={},bool train=false,std::vector<std::size_t> group_targets={});
}
