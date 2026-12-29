#pragma once
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstring>
#include <span>
#include <stdexcept>
#include <vector>
#include <openssl/sha.h>
#include <zlib.h>

namespace ghx_trial {
// Non-owning view of an immutable GXT2 member. One cache per reader.
class Notes {
    using U = std::uint64_t;
    using Bytes = std::span<const unsigned char>;
    Bytes file;
    std::vector<U> offsets, cache;
    U width, words, digest_start, cached = UINT64_MAX;

    static void require(bool valid) {
        if (!valid) throw std::runtime_error("invalid or unsupported native GXT2 data");
    }
    static U get(Bytes b, U pos, unsigned n = 8) {
        require(pos <= b.size() && n <= b.size()-pos);
        U v = 0;
        for (unsigned i=0; i<n; ++i) v |= U(b[pos+i]) << (8*i);
        return v;
    }
    static void invert(std::vector<U>& v, unsigned mode) {
        if (!mode) return;
        if (mode <= 3) {
            U prev=0, delta=0;
            for (auto& x : v) {
                if (mode == 3) prev ^= x;
                else {
                    delta = mode == 1 ? x : delta+x;
                    prev += delta;
                }
                x = prev;
            }
            return;
        }
        std::vector<U> tmp(v.size());
        if (mode == 4) {
            for (size_t j=0; j<64; ++j)
                for (size_t i=0; i<v.size(); ++i) {
                    const auto k = j*v.size()+i;
                    tmp[i] |= ((v[k/64] >> (k%64)) & U(1)) << j;
                }
            v.swap(tmp);
            return;
        }
        std::vector<size_t> sizes;
        for (auto n=v.size(); n>1; n=(n+1)/2) sizes.push_back(n);
        while (!sizes.empty()) {
            auto n=sizes.back(), half=(n+1)/2;
            sizes.pop_back();
            for (size_t i=0; i<n/2; ++i) {
                U d=v[half+i];
                tmp[2*i]=v[i]-(d>>1);
                tmp[2*i+1]=tmp[2*i]+d;
            }
            if (n%2) tmp[n-1]=v[half-1];
            std::copy_n(tmp.begin(),n,v.begin());
        }
    }
    void load(U block) {
        const auto size = offsets[block+1]-offsets[block];
        const auto data = file.subspan(28+offsets[block],size);
        const U n=std::min(width,words-block*width);
        require(data[0]==0 && data[1]<=5 && get(data,2,4)==n);
        constexpr char label[]="GHX-trial-block";
        std::vector<unsigned char> input(label,label+sizeof label);
        for (U v : {block,size})
            for (unsigned j=0;j<8;++j) input.push_back(static_cast<unsigned char>(v>>(8*j)));
        input.insert(input.end(),data.begin(),data.end());
        unsigned char digest[32];
        require(SHA256(input.data(),input.size(),digest)!=nullptr &&
                std::memcmp(digest,file.data()+digest_start+32*block,32)==0);
        std::vector<unsigned char> raw(n*8);
        uLongf dst=raw.size();
        uLong src=size-6;
        require(uncompress2(raw.data(),&dst,data.data()+6,&src)==Z_OK &&
                dst==raw.size() && src==size-6);
        std::vector<U> decoded(n);
        for (U i=0;i<n;++i) decoded[i]=get(raw,i*8);
        invert(decoded,data[1]);
        cache.swap(decoded);
        cached=block;
    }
    U word(U index) {
        if (index/width != cached) load(index/width);
        return cache[index%width];
    }
public:
    explicit Notes(Bytes bytes, U max_notes) : file(bytes) {
        require(file.size()>=28 && !std::memcmp(file.data(),"GXT2",4));
        width=get(file,4,4);
        words=get(file,8);
        require(width && width<=65536 && words && words<=width*65536 &&
                (words-1)%5==0 && count()<=max_notes);
        const U blocks=1+(words-1)/width, payload=get(file,16), dir=get(file,24,4);
        require(dir==5+8*(blocks+1) && payload<=file.size()-28 &&
                file.size()-28-payload==dir+32*blocks);
        U base=28+payload;
        digest_start=base+dir;
        require(file[base]==0 && get(file,base+1,4)==blocks);
        for (U i=0;i<=blocks;++i) {
            U end=get(file,base+5+i*8);
            require(end<=payload && (i ? end>offsets.back() && end-offsets.back()>6 &&
                    end-offsets.back()<=2097152 : end==0));
            offsets.push_back(end);
        }
        require(offsets.back()==payload && word(0)==0x315345544f4e5847ULL);
    }
    U count() const { return (words-1)/5; }
    std::array<U,5> at(U ordinal) {
        if (ordinal>=count()) throw std::out_of_range("note ordinal");
        std::array<U,5> result{};
        for (U j=0;j<5;++j) result[j]=word(1+5*ordinal+j);
        return result;
    }
};
}
