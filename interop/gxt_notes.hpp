#pragma once
#include <algorithm>
#include <array>
#include <bit>
#include <cstdlib>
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
        if (mode==6) {
            require(v.size()>=6);
            const size_t count=(v.size()-1)/5;
            auto out=v;
            U mask=0,base=0;
            for(size_t j=0;j<count;++j) {
                for(unsigned k=0;k<5;++k) out[1+5*j+k]=v[1+count*k+j];
                U& lane=out[2+5*j];
                if(lane) {
                    require(!mask && (lane>>32)<64);
                    base=(lane>>32)*32;
                    mask=lane&0xffffffffu;
                } else {
                    require(j && out[1+5*j]==out[1+5*(j-1)] &&
                            out[4+5*j]==out[4+5*(j-1)]);
                }
                require(mask!=0);
                lane=base+std::countr_zero(mask);
                mask&=mask-1;
            }
            require(!mask);
            v.swap(out);
            return;
        }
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
    using Buffer = std::vector<unsigned char>;
    static Buffer rans(Bytes b, size_t n, unsigned lanes=1) {
        constexpr unsigned low=1u<<23;
        struct Slot { unsigned symbol, freq, start; };
        std::array<Slot,4096> slots;
        unsigned count=get(b,0,2), total=0;
        require(count && count<=256);
        size_t pos=2;
        int previous=-1;
        for (unsigned i=0;i<count;++i) {
            int symbol=get(b,pos,1);
            unsigned freq=get(b,pos+1,2);
            pos+=3;
            require(symbol>previous && freq && freq<=4096-total);
            previous=symbol;
            std::fill_n(slots.begin()+total,freq,Slot{unsigned(symbol),freq,total});
            total+=freq;
        }
        require(total==4096);
        unsigned states[4]{};
        for (unsigned i=0;i<lanes;++i) {
            states[i]=get(b,pos,4);
            require(states[i]>=low && states[i]<low*256u);
            pos+=4;
        }
        Buffer out(n);
        for (size_t i=0;i<n;++i) {
            auto& state=states[i%lanes];
            unsigned k=state&4095;
            auto [symbol,freq,start]=slots[k];
            out[i]=symbol;
            state=freq*(state>>12)+k-start;
            while (state<low) state=(state<<8)|get(b,pos++,1);
        }
        require(pos==b.size());
        for (unsigned i=0;i<lanes;++i) require(states[i]==low);
        return out;
    }
    static Buffer grouped(Bytes b, size_t n, unsigned tag) {
        const unsigned groups=tag==4 ? 8 : tag==5 ? 16 : get(b,0,1);
        require(groups && groups<=32);
        size_t pos=tag==4 ? 32 : tag==5 ? 128 : 1+9*groups;
        require(pos<=b.size());
        std::array<Buffer,32> parts;
        int last=-1;
        size_t remaining=n;
        for (unsigned i=0;i<groups;++i) {
            int id=tag==6 ? get(b,1+9*i,1) : i;
            size_t len=tag==4 ? n/8 : get(b,tag==5 ? 8*i : 2+9*i,4);
            size_t bytes=get(b,tag==4 ? 4*i : tag==5 ? 4+8*i : 6+9*i,4);
            require(id>last && id<32 && len<=remaining && bytes<=b.size()-pos);
            last=id;
            if (len) parts[id]=rans(b.subspan(pos,bytes),len);
            else require(tag==5 && !bytes);
            remaining-=len;
            pos+=bytes;
        }
        require(!remaining && pos==b.size());
        Buffer out(n);
        size_t cursor[32]{};
        unsigned prev=0;
        for (size_t i=0;i<n;++i) {
            unsigned id=tag==4 ? i%8 : tag==5 ? prev>>4 : (i%8)*4+(prev>>6);
            require(cursor[id]<parts[id].size());
            prev=out[i]=parts[id][cursor[id]++];
        }
        return out;
    }
    static Buffer arithmetic(Bytes b, size_t n, bool adaptive) {
        require(b.size()>=5 && b[0]==0);
        uint32_t code=0, interval=UINT32_MAX, history=0;
        for (int i=1;i<=4;++i) code=(code<<8)|b[i];
        require(code<interval);
        size_t pos=5;
        std::vector<int> prob(adaptive ? 6400 : 4*65536, adaptive ? 32768 : 2048);
        Buffer counts(adaptive ? 0 : prob.size());
        int weights[3]={256,256,256};
        Buffer out(n);
        for (size_t i=0;i<n;++i) {
            unsigned prefix=1;
            while (prefix<256) {
                unsigned k[4]={prefix,0,0,0};
                int sum=0, scale=0;
                if (adaptive) {
                    k[1]=256+(i%8)*256+prefix;
                    k[2]=2304+((history&255)>>4)*256+prefix;
                } else {
                    k[1]=65536+(history&255)*256+prefix;
                    k[2]=131072+(((history&65535)*257 ^ prefix*251)&65535);
                    k[3]=196608+(((history&65535)*40503u ^ (history>>16)*509 ^ prefix*257)&65535);
                }
                for (int j=0;j<(adaptive?3:4);++j) {
                    int w=adaptive ? weights[j] : counts[k[j]]+1;
                    sum+=w*prob[k[j]];
                    scale+=w;
                }
                int p=sum/scale;
                if (adaptive) p=std::clamp((65536-p)>>4,1,4095);
                uint32_t bound=(interval>>12)*p;
                bool bit=code>=bound;
                if (bit) { code-=bound; interval-=bound; }
                else interval=bound;
                while (interval<(1u<<24)) {
                    interval<<=8;
                    code=(code<<8)|get(b,pos++,1);
                }
                require(code<interval);
                int target=adaptive ? (bit?65535:0) : (bit?1:4095);
                int mean=0;
                if (adaptive) {
                    for (int j=0;j<3;++j) mean+=std::abs(target-prob[k[j]]);
                    mean/=3;
                }
                for (int j=0;j<(adaptive?3:4);++j) {
                    int& value=prob[k[j]];
                    int d=target-value;
                    value+=(d+(d>0?31:-31))/32;
                    if (adaptive) {
                        value=std::clamp(value,1,65535);
                        weights[j]=std::clamp(weights[j]+(mean-std::abs(d))/1024,32,2048);
                    } else if (counts[k[j]]<15) ++counts[k[j]];
                }
                prefix=prefix*2+bit;
            }
            out[i]=prefix-256;
            history=((history<<8)|out[i])&0xffffff;
        }
        require(pos==b.size() && code==0);
        return out;
    }
    void directory(Bytes d, U blocks, U payload) {
        require(d.size()>=5);
        auto append=[&](U end) {
            require(end<=payload && (offsets.empty() ? end==0 :
                    end>offsets.back() && end-offsets.back()>6 && end-offsets.back()<=2097152));
            offsets.push_back(end);
        };
        U n=blocks+1;
        if (d[0]<=1) {
            unsigned bytes=d[0] ? get(d,5,1) : 8;
            U start=5+d[0];
            require(get(d,1,4)==blocks && bytes && bytes<=8 && d.size()==start+n*bytes);
            for (U i=0;i<n;++i) append(get(d,start+i*bytes,bytes));
        } else {
            require(d[0]==2 && get(d,1,4)==n && get(d,6)==payload);
            unsigned low=0;
            for (U v=payload/n;v>1;v>>=1) ++low;
            require(d[5]==low);
            U start=14+(n*low+7)/8, bits=(payload>>low)+n;
            require(d.size()==start+(bits+7)/8);
            for (U j=0;j<bits;++j) {
                if (!(d[start+j/8] & (1u<<(j%8)))) continue;
                U i=offsets.size();
                require(i<n && j-i<=(payload>>low));
                U value=(j-i)<<low;
                for (unsigned b=0;b<low;++b) {
                    U k=i*low+b;
                    value|=U((d[14+k/8]>>(k%8))&1)<<b;
                }
                append(value);
            }
        }
        require(offsets.size()==n && offsets.back()==payload);
    }
    void load(U block) {
        const auto size = offsets[block+1]-offsets[block];
        const auto data = file.subspan(28+offsets[block],size);
        const U n=std::min(width,words-block*width);
        require(data[0]<=7 && (data[1]<=5 || (data[0]==0 && data[1]==6)) && get(data,2,4)==n);
        constexpr char label[]="GHX-trial-block";
        std::vector<unsigned char> input(label,label+sizeof label);
        for (U v : {block,size})
            for (unsigned j=0;j<8;++j) input.push_back(static_cast<unsigned char>(v>>(8*j)));
        input.insert(input.end(),data.begin(),data.end());
        unsigned char digest[32];
        require(SHA256(input.data(),input.size(),digest)!=nullptr &&
                std::memcmp(digest,file.data()+digest_start+32*block,32)==0);
        std::vector<unsigned char> raw(n*8);
        const auto body=data.subspan(6);
        switch (data[0]) {
        case 0: {
            uLongf dst=raw.size();
            uLong src=body.size();
            require(uncompress2(raw.data(),&dst,body.data(),&src)==Z_OK &&
                    dst==raw.size() && src==body.size());
            break;
        }
        case 1: case 3: raw=rans(body,n*8,data[0]==1 ? 1 : 4); break;
        case 2: case 7: raw=arithmetic(body,n*8,data[0]==7); break;
        default: raw=grouped(body,n*8,data[0]);
        }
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
        require(dir<=5+8*(blocks+1) && payload<=file.size()-28 &&
                file.size()-28-payload==dir+32*blocks);
        digest_start=28+payload+dir;
        directory(file.subspan(28+payload,dir),blocks,payload);
        require(word(0)==0x315345544f4e5847ULL);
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
