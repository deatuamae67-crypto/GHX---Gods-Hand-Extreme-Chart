#include "ghx/strict_transport.hpp"
#include "ghx/reader.hpp"
#include "ghx/explicit_id_research.hpp"
#include <algorithm>
#include <array>
#include <cstdio>
#include <istream>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <openssl/evp.h>
#define ZSTD_STATIC_LINKING_ONLY
#include <zstd.h>

namespace ghx::research {
namespace {
using U = std::uint64_t;
using View = std::string_view;
using Sink = std::function<void(View)>;
constexpr std::size_t chunk = 64u << 10;
constexpr U inner_limit = 1u << 20;
constexpr U window_limit = 128u << 20;

void require(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}

// A non-seekable input. Reaching the wire budget is not proof of EOF.
struct Input {
    std::istream& src;
    U left;
    std::size_t read(char* dst, std::size_t size) {
        size = static_cast<std::size_t>(std::min<U>(size, left));
        if (!size || src.eof()) return 0;
        src.read(dst, static_cast<std::streamsize>(size));
        if (src.bad() || (src.fail() && !src.eof())) throw std::ios_base::failure("transport read");
        const auto n = static_cast<std::size_t>(src.gcount());
        left -= n;
        return n;
    }
    void end() {
        if (!src.eof()) {
            const auto next = src.peek();
            if (src.bad() || (src.fail() && !src.eof())) throw std::ios_base::failure("transport EOF");
            require(next == std::char_traits<char>::eof(), "trailing transport bytes or wire budget");
        }
    }
    // Alternate outer codecs have a 1 MiB maximum. Three minimal bytes suffice.
    std::size_t outer_size(U minimum, U limit) {
        U size = 0;
        for (unsigned j = 0; j < 3; ++j) {
            char raw;
            require(read(&raw, 1) == 1, "truncated outer length");
            const auto b = static_cast<unsigned char>(raw);
            size |= U(b & 127) << (j * 7);
            if (!(b & 128)) {
                require((!j || b) && size >= minimum && size <= std::min(limit, inner_limit),
                        "invalid outer length or byte budget");
                return static_cast<std::size_t>(size);
            }
        }
        throw std::runtime_error("oversized outer length");
    }
};

void zstd_frame(Input& source, U minimum, U limit, const Sink& emit) {
    std::string compressed(chunk, '\0'), plain(chunk, '\0');
    auto n = source.read(compressed.data(), compressed.size());
    ZSTD_frameHeader header{};
    const auto status = ZSTD_getFrameHeader(&header, compressed.data(), n);
    require(status == 0 && header.frameType == ZSTD_frame && header.checksumFlag &&
            !header.dictID && header.windowSize <= window_limit &&
            header.frameContentSize != ZSTD_CONTENTSIZE_UNKNOWN &&
            header.frameContentSize != ZSTD_CONTENTSIZE_ERROR &&
            header.frameContentSize >= minimum && header.frameContentSize <= limit,
            "Zstandard header or byte budget");
    std::unique_ptr<ZSTD_DStream, decltype(&ZSTD_freeDStream)> decoder(
        ZSTD_createDStream(), &ZSTD_freeDStream);
    if (!decoder) throw std::bad_alloc();
    require(!ZSTD_isError(ZSTD_initDStream(decoder.get())), "Zstandard initialization");
    ZSTD_inBuffer in{compressed.data(), n, 0};
    U produced = 0;
    for (;;) {
        ZSTD_outBuffer out{plain.data(), plain.size(), 0};
        const auto before = in.pos;
        const auto remaining = ZSTD_decompressStream(decoder.get(), &out, &in);
        require(!ZSTD_isError(remaining) && out.pos <= header.frameContentSize - produced,
                "invalid Zstandard stream");
        if (out.pos) emit(View(plain.data(), out.pos));
        produced += out.pos;
        if (!remaining) {
            require(in.pos == in.size && produced == header.frameContentSize,
                    "Zstandard frame extent or trailing data");
            source.end();
            return;
        }
        require(in.pos != before || out.pos, "incomplete Zstandard frame");
        if (in.pos == in.size) {
            n = source.read(compressed.data(), compressed.size());
            in = {compressed.data(), n, 0};
            // A full output buffer can leave buffered output in the decoder.
            require(n || out.pos == out.size, "truncated Zstandard frame");
        }
    }
}

void outer(Input& in, unsigned mode, U minimum, U limit, const Sink& emit) {
    if (!mode) return zstd_frame(in, minimum, limit, emit);
    const auto size = in.outer_size(minimum, limit);
    std::string wire(size, '\0');
    wire.resize(in.read(wire.data(), size));
    in.end();
    emit(decode_explicit_bytes(mode, wire, size));
}

using Digest = std::array<unsigned char, 32>;
struct Hash {
    std::unique_ptr<EVP_MD_CTX, decltype(&EVP_MD_CTX_free)> ctx{EVP_MD_CTX_new(), &EVP_MD_CTX_free};
    Hash() {
        if (!ctx || EVP_DigestInit_ex(ctx.get(), EVP_sha256(), nullptr) != 1)
            throw std::logic_error("SHA-256 initialization");
    }
    void update(View bytes) {
        if (EVP_DigestUpdate(ctx.get(), bytes.data(), bytes.size()) != 1)
            throw std::logic_error("SHA-256 update");
    }
    Digest finish() {
        Digest result{};
        unsigned size = 0;
        if (EVP_DigestFinal_ex(ctx.get(), result.data(), &size) != 1 || size != result.size())
            throw std::logic_error("SHA-256 finalization");
        return result;
    }
};
View as_bytes(const Digest& digest) {
    return {reinterpret_cast<const char*>(digest.data()), digest.size()};
}

template<class Consumer>
V10TransportHeader with_verified_body(std::istream& source, U max_input_bytes, U max_body_bytes,
                                      Consumer&& consume) {
    Input in{source, max_input_bytes};
    std::string header(38, '\0');
    require(in.read(header.data(), header.size()) == header.size(), "truncated transport header");
    auto fields = parse_v10_transport_header(header);
    const auto close = [](std::FILE* file) { std::fclose(file); };
    std::unique_ptr<std::FILE, decltype(close)> pending(std::tmpfile(), close);
    if (!pending) throw std::ios_base::failure("cannot open transport scratch file");
    Hash body;
    U staged = 0;
    const auto stage = [&](View data) {
        require(data.size() <= max_body_bytes - staged, "transport body budget");
        if (std::fwrite(data.data(), 1, data.size(), pending.get()) != data.size())
            throw std::ios_base::failure("transport scratch write");
        body.update(data);
        staged += data.size();
    };
    if (fields.layered) {
        std::string inner;
        outer(in, fields.outer_mode, 13, std::min(max_body_bytes, inner_limit),
              [&](View data) { inner.append(data); });
        std::istringstream stream(inner, std::ios::in | std::ios::binary);
        Input nested{stream, inner.size()};
        zstd_frame(nested, 4, max_body_bytes, stage);
    } else {
        outer(in, fields.outer_mode, 4, max_body_bytes, stage);
    }
    Hash binding;
    binding.update(View(header).substr(0, 6));
    const auto body_digest = body.finish();
    binding.update(as_bytes(body_digest));
    const auto computed = binding.finish();
    require(as_bytes(computed) == fields.body_binding, "GHXS body binding");

    // Never expose tentative output to a downstream frame reader.
    if (std::fflush(pending.get()) != 0 || std::fseek(pending.get(), 0, SEEK_SET) != 0)
        throw std::ios_base::failure("transport scratch rewind");
    consume(fields, pending.get(), staged);
    return fields;
}

struct ProjectionInput {
    std::FILE* file;
    U left;
    void read(char* data, std::size_t n) {
        require(n <= left, "truncated projection");
        if (std::fread(data, 1, n, file) != n)
            throw std::ios_base::failure("transport scratch read");
        left -= n;
    }
    std::string take(U n) {
        require(n <= left && n <= std::string().max_size(), "projected byte extent");
        std::string data(static_cast<std::size_t>(n), '\0');
        read(data.data(), data.size());
        return data;
    }
    unsigned byte() {
        char c;
        read(&c, 1);
        return static_cast<unsigned char>(c);
    }
};

template<class Next>
U number(Next next) {
    U n = 0;
    for (unsigned i = 0; i < 10; ++i) {
        const auto b = next();
        require(i < 9 || b <= 1, "projected integer overflow");
        n |= U(b & 127) << (7 * i);
        if (!(b & 128)) {
            require(!i || b, "nonminimal projected integer");
            return n;
        }
    }
    throw std::runtime_error("projected integer overflow");
}

void walk_frames(ProjectionInput in, const V10Projection& header, const V10FrameVisitor& visit) {
    constexpr U max_block_bytes = U(8) << 20;
    constexpr U legacy_limit = max_block_bytes + 41 - 32;
    constexpr U filtered_limit = legacy_limit + (64u << 10);
    U seen = 0;
    for (U index = 0; index < header.frames; ++index) {
        // Only the last frame extends implicitly to the end of the projection.
        const U size = index + 1 == header.frames ? in.left : number([&]{ return in.byte(); });
        require(size >= 4 && size <= filtered_limit, "projected frame extent");
        const auto compact = in.take(size);
        const bool dense = (static_cast<unsigned char>(compact.front()) & 64) != 0;
        const auto expanded = expand_v10_frame(compact, header.transport.paired);
        const auto tag = static_cast<unsigned char>(expanded.front());
        require(tag == 54 || tag == 55 || tag == 56, "projected frame tag");
        require(tag == 56 || expanded.size() <= legacy_limit, "legacy frame extent");
        std::size_t pos = 1;
        const auto next = [&]{
            require(pos < expanded.size(), "truncated frame header");
            return static_cast<unsigned char>(expanded[pos++]);
        };
        const U rows = number(next), raw = number(next);
        require(rows && rows <= raw / 9 && raw <= max_block_bytes && rows <= header.notes - seen,
                "projected row count or raw extent");
        const View magic = tag == 54 ? "GHE4" : tag == 55 ? "GHE5" : "GHE6";
        require(expanded.size() - pos > magic.size() && View(expanded).substr(pos, 4) == magic,
                "projected payload tag");
        if (visit) visit(header, V10ProjectedFrame{index, seen, rows, raw, dense, expanded});
        seen += rows;
    }
    require(!in.left && seen == header.notes, "projected total or trailing bytes");
}
}

V10TransportHeader read_v10_transport(std::istream& source, U max_input_bytes, U max_body_bytes,
                                      const Sink& consume) {
    require(bool(consume), "missing transport sink");
    return with_verified_body(source, max_input_bytes, max_body_bytes,
        [&](const V10TransportHeader&, std::FILE* file, U bytes) {
            ProjectionInput in{file, bytes};
            std::string buf(chunk, '\0');
            while (in.left) {
                const auto n = static_cast<std::size_t>(std::min<U>(in.left, buf.size()));
                in.read(buf.data(), n);
                consume(View(buf.data(), n));
            }
        });
}

V10Projection read_v10_projection(std::istream& source, const V10ProjectionLimits& limits,
                                  const V10FrameVisitor& visitor) {
    V10Projection result{};
    with_verified_body(source, limits.wire_bytes, limits.body_bytes,
        [&](const V10TransportHeader& fields, std::FILE* file, U bytes) {
            ProjectionInput in{file, bytes};
            const auto next = [&]{ return in.byte(); };
            const U length = number(next);
            const auto bound = static_cast<std::size_t>(std::min<U>(limits.metadata_bytes, limits.body_bytes));
            require(length && length / 2 + length % 2 <= bound, "projected metadata extent");
            result.transport = fields;
            result.chart_json = expand_v10_metadata(in.take(length), bound);
            ghx::validate_json_object(result.chart_json, limits.metadata_nodes);
            result.notes = number(next);
            result.frames = number(next);
            require(result.notes <= limits.max_notes && result.frames <= limits.max_frames &&
                    result.frames <= result.notes && bool(result.notes) == bool(result.frames) &&
                    result.frames <= in.left / 5, "projected counters or limit");
            // A bad final frame must not leak callbacks for a valid prefix.
            // Save the position without converting it to a possibly 32-bit long.
            std::fpos_t start{};
            if (visitor && std::fgetpos(file, &start) != 0)
                throw std::ios_base::failure("projection position");
            walk_frames(in, result, {});
            if (visitor && result.frames) {
                if (std::fsetpos(file, &start) != 0)
                    throw std::ios_base::failure("projection rewind");
                walk_frames(in, result, visitor);
            }
        });
    return result;
}
}
