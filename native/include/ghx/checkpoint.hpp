#pragma once
#include <cstdint>
#include <filesystem>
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
// Advance an existing native-backed schema-1 workspace, without Python
// or subprocesses. Final archive assembly remains a separate operation.
PrefixAdvance advance_prefix_workspace(const std::filesystem::path& source,const std::filesystem::path& stage,
                                      const std::filesystem::path& index,const std::filesystem::path& workspace,
                                      const std::filesystem::path& executable,unsigned workers=1,
                                      std::uint64_t stop_after=0);
}
