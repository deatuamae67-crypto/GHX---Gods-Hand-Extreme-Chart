#include "ghx/strict_transport.hpp"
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
}

V10TransportHeader read_v10_transport(std::istream& source, U max_input_bytes, U max_body_bytes,
                                      const Sink& consume) {
    require(bool(consume), "missing transport sink");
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
    std::string buf(chunk, '\0');
    while (staged) {
        const auto n = static_cast<std::size_t>(std::min<U>(staged, buf.size()));
        if (std::fread(buf.data(), 1, n, pending.get()) != n)
            throw std::ios_base::failure("transport scratch read");
        consume(View(buf.data(), n));
        staged -= n;
    }
    return fields;
}
}
