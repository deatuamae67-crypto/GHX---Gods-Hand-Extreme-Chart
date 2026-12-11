#pragma once
#include <cstddef>
#include <memory>
#include <string>
#include <string_view>
#include <cstdint>
namespace ghx::research {
class IndexedEntropyView {
public:
    IndexedEntropyView(unsigned tag,std::string payload,std::size_t expected);
    ~IndexedEntropyView();
    IndexedEntropyView(const IndexedEntropyView&)=delete;
    IndexedEntropyView& operator=(const IndexedEntropyView&)=delete;
    void verify(std::string_view sha256);
    struct Record {std::uint32_t section;std::string_view note;};
    Record record_at(std::size_t ordinal) const;
    std::size_t rows() const;
    std::size_t stride() const;
private:
    struct Impl;
    std::unique_ptr<Impl> impl_;
};
}
