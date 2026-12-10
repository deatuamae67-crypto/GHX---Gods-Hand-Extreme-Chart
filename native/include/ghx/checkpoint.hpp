#pragma once
#include <cstdint>
#include <filesystem>
#include <string>
namespace ghx {
struct PrefixRecovery {
    std::uint64_t chunks=0,notes=0,blocks=0,verified_bytes=0,discarded_bytes=0,files=0;
};
// Local private workspace only. Acquires the same lock as the Python
// encoder. Checks every committed prefix before mutating any stream.
// Not a proof that a checkpoint belongs to a particular source chart.
PrefixRecovery recover_prefix_workspace(const std::filesystem::path&,bool repair=false);
// Validate a caller-prepared state.next.json and commit it atomically.
// Existing state and all committed prefixes must remain valid; no initialization.
// This administrative operation performs full prefix scans, not incremental hashing.
PrefixRecovery commit_prefix_workspace(const std::filesystem::path&);
struct PrefixAdvance {
    std::uint64_t recovered_chunks=0,new_chunks=0,notes=0,blocks=0,initial_hash_bytes=0,append_hash_bytes=0,discarded_bytes=0;
    bool complete=false;
};
struct PrefixInitOptions {
    std::string profile="absolute";
    std::uint64_t block_size=8u<<20,page_rows=256,section_rows=0,group_width=0,max_notes=10000000;
    bool indexed=true,compact=true,adaptive=false,persist_pages=false;
};
void init_prefix_workspace(const std::filesystem::path& source,const std::filesystem::path& stage,
                           const std::filesystem::path& index,const std::filesystem::path& workspace,
                           const std::filesystem::path& executable,const PrefixInitOptions& options);
struct PrefixFinal {std::uint64_t notes=0,blocks=0,bytes=0;std::string record_sha256;};
PrefixFinal finalize_prefix_workspace(const std::filesystem::path& source,const std::filesystem::path& stage,
                                    const std::filesystem::path& index,const std::filesystem::path& workspace,
                                    const std::filesystem::path& destination,const std::filesystem::path& executable);
// Advance an existing native-backed schema-1 workspace, without Python
// or subprocesses. Final archive assembly remains a separate operation.
PrefixAdvance advance_prefix_workspace(const std::filesystem::path& source,const std::filesystem::path& stage,
                                      const std::filesystem::path& index,const std::filesystem::path& workspace,
                                      const std::filesystem::path& executable,unsigned workers=1,
                                      std::uint64_t stop_after=0);
}
