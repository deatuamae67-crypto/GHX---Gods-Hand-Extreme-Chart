#pragma once
#include "ghx/reader.hpp"
#include <cstdint>
#include <filesystem>
#include <functional>
#include <memory>
#include <string_view>

namespace ghx {
struct StageChunk {
    std::uint64_t begin_byte=0,end_byte=0,begin_note=0,end_note=0,begin_section=0,end_section=0;
    bool pending_before=false,pending_after=false;
};
struct StageScan {
    std::uint64_t notes=0,sections=0,chunks=0,event_bytes=0;
};
using StageSectionVisitor=std::function<void(std::uint32_t,std::string_view)>;
struct StageBuild {
    std::uint64_t notes=0,sections=0,chunks=0,stage_bytes=0,index_bytes=0;
    std::string record_sha256;
    std::uint64_t recovered_chunks=0,recovered_notes=0,new_chunks=0;
    bool paused=false;
};
// Parse source once, emitting GXST and GXSI concurrently; verify candidates
// before publication. Native lexical spelling, not Python canonical JSON.
StageBuild build_stage_pair(const std::filesystem::path& source,const std::filesystem::path& stage,
                           const std::filesystem::path& index,std::uint64_t target=1048576,
                           std::uint64_t budget=default_note_budget,
                           const std::filesystem::path& workspace={},std::uint64_t stop_after=0);
// Single caller; file handles and callbacks must not be used concurrently.
// Immutable pair in a private directory. Full verify checks the source
// fingerprint, not provenance of a maliciously forged staging cache.
class StageIndex {
public:
    StageIndex(const std::filesystem::path& stage,const std::filesystem::path& index);
    ~StageIndex();
    StageIndex(const StageIndex&)=delete;
    StageIndex& operator=(const StageIndex&)=delete;
    std::uint64_t notes() const;
    std::uint64_t sections() const;
    std::uint64_t chunks() const;
    StageChunk chunk(std::uint64_t);
    std::uint64_t locate(std::uint64_t ordinal);
    StageScan verify(const std::filesystem::path& source,std::uint64_t budget=default_note_budget);
    // Selective operations require a previously fully verified immutable pair.
    // Every selected chunk is authenticated before callbacks.
    StageScan visit_chunk(std::uint64_t,const NoteVisitor& = {},const StageSectionVisitor& = {});
    StageScan records(std::uint64_t begin,std::uint64_t end,const NoteVisitor& = {},
                      std::uint64_t budget=default_note_budget);
    std::string_view root_json() const;
private:
    struct Impl;std::unique_ptr<Impl> impl_;
};
}
