#pragma once
#include "gxt_playback.hpp"
#include <array>
#include <bit>
#include <span>
#include <openssl/sha.h>

namespace ghx_trial {
// Local cache only. SHA-256 detects stale data and accidental corruption.
// Never accept a cache from an untrusted chart author.
class Timeline {
    using U=std::uint64_t;
    using Bytes=std::span<const unsigned char>;
    using Buffer=std::vector<unsigned char>;
    static constexpr U magic=0x31454d4954584747ULL;
    static auto digest(Bytes data) {
        std::array<unsigned char,32> out{};
        if (!SHA256(data.data(),data.size(),out.data()))
            throw std::runtime_error("timeline digest failed");
        return out;
    }
    static void put(Buffer& out,U value) {
        for (unsigned j=0;j<8;++j) out.push_back(value>>(8*j));
    }
    static U get(Bytes data,size_t pos) {
        U result=0;
        for (unsigned j=0;j<8;++j) result|=U(data[pos+j])<<(8*j);
        return result;
    }
public:
    // Build once at import. clock_id must change with the tick conversion.
    template<class Source,class Decode>
    static Buffer build(Source& source, Bytes archive, U clock_id, U limit, Decode clock) {
        Playback<Source> validated(source,limit,clock,0);
        Buffer out;
        put(out,magic);
        put(out,source.count());
        put(out,clock_id);
        auto id=digest(archive);
        out.insert(out.end(),id.begin(),id.end());
        for (auto tick:validated.page_ends()) put(out,std::bit_cast<U>(tick));
        auto sum=digest(out);
        out.insert(out.end(),sum.begin(),sum.end());
        return out;
    }

    template<class Source,class Decode>
    static Playback<Source> open(Source& source, Bytes archive, U clock_id,
                                 U limit, Decode clock, Bytes data) {
        const U n=source.count(), pages=n/256+(n%256!=0);
        if (n>limit || data.size()!=88+8*pages || get(data,0)!=magic ||
            get(data,8)!=n || get(data,16)!=clock_id)
            throw std::invalid_argument("wrong timeline dimensions or clock");
        auto sum=digest(data.first(data.size()-32));
        if (!std::equal(sum.begin(),sum.end(),data.end()-32))
            throw std::invalid_argument("damaged timeline");
        auto id=digest(archive);
        if (!std::equal(id.begin(),id.end(),data.begin()+24))
            throw std::invalid_argument("stale timeline");
        std::vector<std::int64_t> ends;
        ends.reserve(pages);
        for (U i=0;i<pages;++i)
            ends.push_back(std::bit_cast<std::int64_t>(get(data,56+8*i)));
        return Playback<Source>(typename Playback<Source>::Indexed{},source,limit,
                                clock,std::move(ends));
    }
};
}
