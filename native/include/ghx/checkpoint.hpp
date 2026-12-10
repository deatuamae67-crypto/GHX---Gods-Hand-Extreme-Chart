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
}
