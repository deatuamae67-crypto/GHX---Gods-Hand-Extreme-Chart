// Optional one-thread block benchmark. Feed the same explicit GHX1 blocks
// to both encoders and check every inverse outside the measured intervals.
#include "ghx/encoder.hpp"
#include "ghx/reader.hpp"
#include <lz4.h>
#include <algorithm>
#include <charconv>
#include <chrono>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

namespace {
using Bytes = std::string;
using Clock = std::chrono::steady_clock;
using Size = std::uint64_t;
struct Input {
    std::vector<std::shared_ptr<const Bytes>> blocks;
    Size notes=0, bytes=0;
    void append(const char* path) {
        ghx::Reader reader(path);
        reader.validate_sections();
        Size previous=0, remaining=reader.declared_notes();
        if (remaining>ghx::default_note_budget) throw std::runtime_error("chart exceeds benchmark note budget");
        for (std::size_t i=0; i<reader.blocks(); ++i) {
            auto block=reader.validated_block_in_order(i,remaining,previous);
            if (block.count>remaining) throw std::runtime_error("incorrect count");
            remaining-=block.count;
            notes+=block.count;
            bytes+=block.bytes->size();
            if (bytes>(1u<<30)) throw std::runtime_error("benchmark exceeds 1 GiB of records");
            blocks.push_back(std::move(block.bytes));
        }
        if (remaining) throw std::runtime_error("incomplete chart");
    }
};

struct Times {
    Size encoded=0;
    Clock::duration encode{}, decode{};
};

Times run(const Input& input, bool rapid) {
    // LZ4 takes caller-owned buffers. Pay the allocations for GHX inside
    // the timed regions just as a user of the two public APIs would.
    std::vector<char> packed, unpacked;
    if (!rapid) {
        packed.resize(LZ4_compressBound(int(ghx::max_block)));
        unpacked.resize(ghx::max_block);
    }
    Times result;
    for (const auto& data : input.blocks) {
        const auto& raw=*data;
        if (rapid) {
            const auto start=Clock::now();
            auto block=ghx::encode_block(raw,ghx::CompressionProfile::rapid);
            const auto middle=Clock::now();
            auto restored=ghx::decode_block(block.codec,block.payload,raw.size());
            const auto end=Clock::now();
            if (restored!=raw) throw std::runtime_error("GHX mismatch");
            result.encoded+=block.payload.size();
            result.encode+=middle-start;
            result.decode+=end-middle;
        } else {
            const auto start=Clock::now();
            int size=LZ4_compress_default(raw.data(),packed.data(),int(raw.size()),int(packed.size()));
            const auto middle=Clock::now();
            if (size<=0) throw std::runtime_error("LZ4 failed");
            int n=LZ4_decompress_safe(packed.data(),unpacked.data(),size,int(raw.size()));
            const auto end=Clock::now();
            if (n!=int(raw.size()) || std::memcmp(raw.data(),unpacked.data(),raw.size()))
                throw std::runtime_error("LZ4 mismatch");
            result.encoded+=Size(size);
            result.encode+=middle-start;
            result.decode+=end-middle;
        }
    }
    return result;
}

struct Samples {
    Size bytes=0;
    std::vector<double> encode, decode;
    void add(Times trial) {
        if (bytes && bytes!=trial.encoded) throw std::runtime_error("unstable encoded length");
        bytes=trial.encoded;
        encode.push_back(std::chrono::duration<double>(trial.encode).count());
        decode.push_back(std::chrono::duration<double>(trial.decode).count());
    }
    static double median(std::vector<double> v) {
        std::sort(v.begin(),v.end());
        return (v[v.size()/2]+v[(v.size()-1)/2])/2;
    }
    void report(Size raw) const {
        std::cout << "{\"payload_bytes\":" << bytes
                  << ",\"encode_MB_s\":" << raw/1e6/median(encode)
                  << ",\"decode_MB_s\":" << raw/1e6/median(decode);
        for (auto list : {&encode,&decode}) {
            std::cout << (list==&encode ? ",\"encode_s\":[" : ",\"decode_s\":[");
            for (std::size_t i=0; i<list->size(); ++i)
                std::cout << (i?",":"") << list->at(i);
            std::cout << "]";
        }
        std::cout << "}";
    }
};
}

int main(int argc,char** argv) try {
    if (argc<3) throw std::runtime_error("usage: ghx-codec-benchmark ROUNDS FILE.ghx [...]");
    unsigned rounds=0;
    const auto last=argv[1]+std::strlen(argv[1]);
    const auto parsed=std::from_chars(argv[1],last,rounds);
    if (parsed.ec!=std::errc{} || parsed.ptr!=last || rounds<1 || rounds>101)
        throw std::runtime_error("rounds must be 1..101");
    Input input;
    for (int i=2; i<argc; ++i) input.append(argv[i]);
    if (input.blocks.empty()) throw std::runtime_error("empty corpus");
    Samples ghx,lz4;
    for (unsigned i=0; i<=rounds; ++i) {
        for (int j=0; j<2; ++j) {
            const bool rapid=(i+j)%2==0;
            const auto timing=run(input,rapid);
            if (i) (rapid?ghx:lz4).add(timing); // discard one warm-up pair
        }
    }
    std::cout << "{\"charts\":" << argc-2 << ",\"blocks\":" << input.blocks.size()
              << ",\"notes\":" << input.notes << ",\"raw_bytes\":" << input.bytes
              << ",\"rounds\":" << rounds << ",\"lz4_version\":\"" << LZ4_versionString()
              << "\",\"lz4\":";
    lz4.report(input.bytes);
    std::cout << ",\"rapid\":";
    ghx.report(input.bytes);
    std::cout << "}\n";
    return 0;
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
