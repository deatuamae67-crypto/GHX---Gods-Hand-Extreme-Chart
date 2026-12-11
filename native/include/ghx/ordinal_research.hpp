#pragma once
#include "ghx/reader.hpp"
#include <memory>
namespace ghx::research {
// Experimental GHXO v1/v2 in-place reader, immutable input required.
// Note views are valid only during the callback.
class OrdinalReader {
public:
    explicit OrdinalReader(const std::filesystem::path&,std::uint64_t budget=default_note_budget);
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
