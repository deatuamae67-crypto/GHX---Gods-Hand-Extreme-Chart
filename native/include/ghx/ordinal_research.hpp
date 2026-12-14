#pragma once
#include "ghx/reader.hpp"
#include "ghx/explicit_lookup.hpp"
#include <memory>
namespace ghx::research {
// Experimental GHXO v1–6 in-place reader, immutable input required.
// Note views are valid only during the callback.
class OrdinalReader {
public:
    // Full admission always visits all occurrences. A bounded private table
    // can authenticate subsequent cold explicit blocks without replaying IDs.
    explicit OrdinalReader(const std::filesystem::path&,std::uint64_t budget=default_note_budget,
                           std::uint64_t authentication_bytes=64ull<<20,std::uint64_t lookup_bytes=0);
    const ExplicitLookup* lookup() const noexcept;
    struct QueryStats {std::uint64_t table_bytes=0,authenticated_loads=0,replayed_loads=0;};
    QueryStats query_stats() const noexcept;
    ~OrdinalReader();
    OrdinalReader(const OrdinalReader&)=delete;
    OrdinalReader& operator=(const OrdinalReader&)=delete;
    std::uint64_t notes() const;
    struct Location {std::size_t block;std::uint64_t first,count;unsigned headers;};
    Location locate(std::uint64_t ordinal);
    void visit(std::uint64_t ordinal,const NoteVisitor&);
private:
    struct Impl;
    std::unique_ptr<Impl> impl_;
};
}
