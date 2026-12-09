#include "ghx/encoder.hpp"
#include <algorithm>
#include <array>
#include <cstdint>
#include <stdexcept>
#include <vector>
#include <zlib.h>
#include <bzlib.h>
#include <lzma.h>
#define ZSTD_STATIC_LINKING_ONLY
#include <zstd.h>

namespace ghx {
namespace {
using U=std::uint64_t;
using I=std::int64_t;
using S=std::string;
using V=std::string_view;
void check(bool b,const char* msg) { if(!b) throw std::runtime_error(msg); }
void le(S& out,U n,unsigned bytes=4) {
    for(unsigned i=0;i<bytes;++i) out.push_back(char((n>>(8*i))&255));
}
U read32(V s,std::size_t p) {
    check(p<=s.size() && s.size()-p>=4,"truncated record");
    U n=0; for(unsigned i=0;i<4;++i) n|=U(static_cast<unsigned char>(s[p+i]))<<(8*i);
    return n;
}
void var(S& s,U n) {
    while(n>=128) {s.push_back(char((n&127)|128)); n>>=7;}
    s.push_back(char(n));
}
U zig(I n) { return n<0?U(-(n+1))*2+1:U(n)*2; }
void blob(S& s,V v) {var(s,v.size()); s.append(v);}
bool digit(char c) {return c>='0' && c<='9';}
struct Predictor {
    unsigned order;
    std::array<I,13> last{},gap{};
    void encode(S& out,V token) {
        bool neg=!token.empty() && token.front()=='-';
        std::size_t i=neg?1:0, first=i;
        I value=0; unsigned scale=0; bool fraction=false;
        bool valid=i<token.size();
        for(;valid && i<token.size();++i) {
            char c=token[i];
            if(c=='.' && !fraction && i>first && i+1<token.size()) {fraction=true;continue;}
            if(!digit(c) || (i==first+1 && token[first]=='0' && !fraction) ||
                value>(1000000000000000000LL-(c-'0'))/10) {valid=false;break;}
            value=value*10+c-'0';
            if(fraction && ++scale>12) valid=false;
        }
        if(!valid || (neg && value==0)) {out.push_back(13);blob(out,token);return;}
        if(neg) value=-value;
        I prediction=order==0?0:order==1?last[scale]:last[scale]+gap[scale];
        out.push_back(char(scale));var(out,zig(value-prediction));
        gap[scale]=value-last[scale];last[scale]=value;
    }
};
S filter(V raw) {
    std::array<S,5> cols;
    Predictor time{2},lane{1},sustain{0};
    std::size_t p=0; U count=0; I prev=0;
    while(p<raw.size()) {
        auto sec=read32(raw,p),n=read32(raw,p+4);p+=8;
        check(n>0 && n<=max_note && n<=raw.size()-p,"invalid raw record");
        V note=raw.substr(p,static_cast<std::size_t>(n));p+=static_cast<std::size_t>(n);
        if(note.front()!='[' || note.back()!=']') return {};
        note.remove_prefix(1);note.remove_suffix(1);
        auto a=note.find(','); if(a==V::npos) return {};
        auto b=note.find(',',a+1); if(b==V::npos) return {};
        auto c=note.find(',',b+1);
        var(cols[0],zig(I(sec)-prev)); prev=I(sec);
        time.encode(cols[1],note.substr(0,a));
        lane.encode(cols[2],note.substr(a+1,b-a-1));
        sustain.encode(cols[3],note.substr(b+1,c==V::npos?V::npos:c-b-1));
        blob(cols[4],c==V::npos?V{}:note.substr(c)); ++count;
    }
    S result;le(result,count);
    for(auto& col:cols) le(result,col.size());
    for(auto& col:cols) result+=col;
    return result;
}
S deflate_bytes(V input,int level,int strategy=Z_DEFAULT_STRATEGY) {
    z_stream z{};
    check(deflateInit2(&z,level,Z_DEFLATED,15,9,strategy)==Z_OK,"zlib init failed");
    S out(deflateBound(&z,static_cast<uLong>(input.size())),'\0');
    z.next_in=reinterpret_cast<Bytef*>(const_cast<char*>(input.data()));
    z.avail_in=static_cast<uInt>(input.size());
    z.next_out=reinterpret_cast<Bytef*>(out.data());z.avail_out=static_cast<uInt>(out.size());
    int r=deflate(&z,Z_FINISH);auto size=z.total_out;deflateEnd(&z);
    check(r==Z_STREAM_END,"zlib compression failed");out.resize(size);return out;
}
S bzip(V input,int level) {
    unsigned n=static_cast<unsigned>(input.size()+input.size()/100+601);
    S out(n,'\0');int r=BZ2_bzBuffToBuffCompress(out.data(),&n,const_cast<char*>(input.data()),
        static_cast<unsigned>(input.size()),level,0,30);
    check(r==BZ_OK,"bzip2 compression failed");out.resize(n);return out;
}
S xz(V input,std::uint32_t preset) {
    S out(lzma_stream_buffer_bound(input.size()),'\0');std::size_t n=0;
    auto r=lzma_easy_buffer_encode(preset,LZMA_CHECK_CRC64,nullptr,
        reinterpret_cast<const std::uint8_t*>(input.data()),input.size(),
        reinterpret_cast<std::uint8_t*>(out.data()),&n,out.size());
    check(r==LZMA_OK,"XZ compression failed");out.resize(n);return out;
}
S zstd(V input,int level) {
    S out(ZSTD_compressBound(input.size()),'\0');
    auto n=ZSTD_compress(out.data(),out.size(),input.data(),input.size(),level);
    check(!ZSTD_isError(n),"Zstandard compression failed");out.resize(n);
    ZSTD_frameHeader header{};
    if(ZSTD_getFrameHeader(&header,out.data(),out.size())!=0 ||
       header.windowSize>max_block || header.frameContentSize!=input.size()) return {};
    return out;
}
S rans(V input) {
    constexpr U scale=4096,low=1u<<23;
    std::array<U,256> count{},freq{},start{};
    std::vector<unsigned> symbols;
    for(unsigned char b:input) ++count[b];
    for(unsigned b=0;b<256;++b) if(count[b]) symbols.push_back(b);
    U free=scale-symbols.size(),sum=0;
    for(auto b:symbols) {freq[b]=1+count[b]*free/input.size();sum+=freq[b];}
    auto rank=symbols;
    std::sort(rank.begin(),rank.end(),[&](unsigned a,unsigned b){
        auto x=count[a]*free%input.size(),y=count[b]*free%input.size();
        return x==y?a<b:x>y;
    });
    for(U i=0;i<scale-sum;++i) ++freq[rank[static_cast<std::size_t>(i)]];
    S out;le(out,symbols.size(),2);U cumulative=0;
    for(auto b:symbols) {start[b]=cumulative;cumulative+=freq[b];out.push_back(char(b));le(out,freq[b],2);}
    U state=low;S stream;
    for(auto it=input.rbegin();it!=input.rend();++it) {
        unsigned b=static_cast<unsigned char>(*it);U f=freq[b];
        while(state>=((low>>12)<<8)*f) {stream.push_back(char(state&255));state>>=8;}
        state=(state/f<<12)+state%f+start[b];
    }
    le(out,state);out.append(stream.rbegin(),stream.rend());return out;
}
S context(V input) {
    std::array<S,17> streams;unsigned ctx=16;
    for(unsigned char b:input) {streams[ctx].push_back(char(b));ctx=b>>4;}
    S head,body;
    for(auto& stream:streams) {
        auto packed=stream.empty()?S{}:rans(stream);
        bool use=packed.size()<stream.size() && !packed.empty();
        head.push_back(char(use));le(head,stream.size());le(head,use?packed.size():stream.size());
        body+=use?packed:stream;
    }
    return head+body;
}
EncodedBlock choose(V data,CompressionProfile profile,bool advanced) {
    EncodedBlock best{0,S(data)};
    auto offer=[&](unsigned id,S payload) {
        if(!payload.empty() && (payload.size()<best.payload.size() ||
           (payload.size()==best.payload.size() && id<best.codec))) best={id,std::move(payload)};
    };
    bool fast=profile==CompressionProfile::fast, absolute=profile==CompressionProfile::absolute;
    offer(1,deflate_bytes(data,fast?1:9));
    if(!fast) {offer(2,bzip(data,9));offer(7,zstd(data,9));}
    if(profile==CompressionProfile::maximum || absolute) {offer(3,xz(data,6));offer(7,zstd(data,19));offer(9,rans(data));}
    if(absolute) {
        for(int strategy:{Z_FILTERED,Z_RLE,Z_HUFFMAN_ONLY}) offer(1,deflate_bytes(data,9,strategy));
        for(int level:{1,5}) offer(2,bzip(data,level));
        offer(3,xz(data,3));offer(3,xz(data,6|LZMA_PRESET_EXTREME));offer(7,zstd(data,3));
        if(advanced) offer(12,context(data));
    }
    return best;
}
S mixed(V filtered,CompressionProfile profile) {
    U count=read32(filtered,0);S header,body;var(header,count);std::size_t p=24;
    for(unsigned i=0;i<5;++i) {
        auto n=read32(filtered,4+4*i);
        check(n>0 && n<=filtered.size()-p,"invalid column length");
        auto best=choose(filtered.substr(p,static_cast<std::size_t>(n)),profile,true);p+=static_cast<std::size_t>(n);
        header.push_back(char(best.codec));var(header,n);var(header,best.payload.size());body+=best.payload;
    }
    check(p==filtered.size(),"invalid columns");return header+body;
}
}
EncodedBlock encode_block(V raw,CompressionProfile profile) {
    check(!raw.empty() && raw.size()<=max_block,"invalid raw block size");
    auto best=choose(raw,profile,true);
    auto offer=[&](unsigned id,S payload) {
        if(!payload.empty() && (payload.size()<best.payload.size() ||
           (payload.size()==best.payload.size() && id<best.codec))) best={id,std::move(payload)};
    };
    if(profile!=CompressionProfile::fast) {
        auto filtered=filter(raw);
        if(!filtered.empty() && filtered.size()<=max_block &&
           decode_block(4,[&]{S p;le(p,filtered.size());p+=deflate_bytes(filtered,1);return p;}(),raw.size())==raw) {
            auto f=choose(filtered,profile,false);
            if(f.codec==1 || f.codec==2 || f.codec==3 || f.codec==7 || f.codec==9) {
                S prefix;le(prefix,filtered.size());prefix+=f.payload;
                offer(f.codec<=3?f.codec+3:f.codec+1,std::move(prefix));
            }
            if(profile==CompressionProfile::absolute) offer(15,mixed(filtered,profile));
        }
    }
    check(decode_block(best.codec,best.payload,raw.size())==raw,"native encoder roundtrip mismatch");
    return best;
}
}
