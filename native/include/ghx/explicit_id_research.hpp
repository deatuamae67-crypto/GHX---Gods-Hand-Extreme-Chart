#pragma once
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <functional>
#include <memory>
#include <string>
#include <string_view>

namespace ghx::research {
// Decode one bounded generic component. Enforce exact input consumption,
// the declared output size and the same resource limits as an ID page.
std::string decode_explicit_bytes(unsigned mode, std::string_view data, std::size_t size);

// Decode one GHE6 ID page, including its mode byte. Includes layered
// component validation and checks unused bits in the last byte.
std::string decode_ghe6_id_page(std::string_view page, std::size_t bits);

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
    // A v10 transport has a body binding in place of individual frame hashes.
    // Reconstruct the ordered records privately and validate every distinct key.
    // This operation does not confer authenticated random access.
    std::string restore_records(const std::function<void(std::string_view)>& validate);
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
