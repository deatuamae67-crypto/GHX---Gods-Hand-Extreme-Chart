#pragma once
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <functional>
#include <memory>
#include <string>
#include <string_view>

namespace ghx::research {
class ExplicitLookup;
// Immutable owned or mapped GHE1..6 payload. Record views remain valid
// until destruction. Verification is linear; queries cache one ID page.
class ExplicitIdView {
public:
    struct Record { std::uint32_t section; std::string_view note; };
    ExplicitIdView(std::string payload, std::size_t expected);
    ExplicitIdView(const std::filesystem::path&, std::uint64_t offset,
                   std::size_t length, std::size_t expected);
    ~ExplicitIdView();
    ExplicitIdView(const ExplicitIdView&) = delete;
    ExplicitIdView& operator=(const ExplicitIdView&) = delete;
    using Visitor = std::function<void(const Record&)>;
    void verify(std::string_view digest, const Visitor& visitor = {});
    Record record_at(std::size_t ordinal);
    std::size_t rows() const noexcept;
    std::size_t stride() const noexcept;
    unsigned width() const noexcept;
private:
    friend class OrdinalReader;
    using BytesVisitor = std::function<void(std::string_view)>;
    void verify_ordered(std::string_view digest,const Visitor&,const BytesVisitor& stream,
                        const BytesVisitor& validate);
    void accept_authenticated_frame();
    void retain_verified_ids(ExplicitLookup&);
    struct Impl;
    std::unique_ptr<Impl> impl_;
};
}
