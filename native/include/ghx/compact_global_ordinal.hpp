#pragma once
#include <cstdint>
#include <functional>
#include <istream>
#include <string>
#include <utility>
#include <vector>

namespace ghx {
// Research metadata reader. Caller owns the seekable immutable stream;
// do not share it concurrently. No note decoding or production dispatch.
class CompactGlobalOrdinal {
public:
    using U = std::uint64_t;
    using Locator = std::pair<U,U>;
    struct Binding { U total, blocks, source_size; std::string source_hash, record_hash; };
    using Next = std::function<bool(Locator&)>;
    CompactGlobalOrdinal(std::istream& stream, U start, U size);
    void verify(const Binding& binding, const Next& expected);
    Locator locator(U bucket);
    U entries() const { return entries_; }
    U stride() const { return stride_; }
    bool verified() const { return verified_; }
private:
    std::istream& stream_;
    U start_, size_, stride_=0, entries_=0, pages_=0, header_=0, data_=0, directory_=0;
    unsigned width_=1;
    Binding binding_{};
    bool verified_=false;
    U cached_page_=UINT64_MAX;
    std::vector<Locator> cache_;
    std::string read_at(U offset, std::size_t n);
    U offset(U page);
    std::vector<Locator> read_page(U page);
};
}
