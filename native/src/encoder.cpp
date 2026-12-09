#include "ghx/encoder.hpp"
#include <algorithm>
#include <array>
#include <cstdint>
#include <map>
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
S arithmetic(V data) {
    std::array<std::vector<unsigned short>,4> prob;
    std::array<std::vector<unsigned char>,4> count;
    for(unsigned i=0;i<4;++i) {
        auto n=i?65536:256;prob[i].assign(n,2048);count[i].assign(n,0);
    }
    U low=0,range=0xffffffffu,pending=1;unsigned cache=0,h=0;S out;
    auto shift=[&]() {
        U lo=low&0xffffffffu,carry=low>>32;
        if(lo<0xff000000u || carry) {
            out.push_back(char((cache+carry)&255));
            out.append(static_cast<std::size_t>(pending-1),char((255+carry)&255));
            cache=unsigned(lo>>24);pending=0;
        }
        ++pending;low=(lo<<8)&0xffffffffu;
    };
    for(unsigned char byte:data) {
        unsigned prefix=1;
        for(int pos=7;pos>=0;--pos) {
            unsigned bit=(byte>>pos)&1;
            std::array<unsigned,4> k{prefix,((h&255)<<8)|prefix,
                (((h&65535)*257)^(prefix*251))&65535,
                (((h&65535)*40503)^((h>>16)*509)^(prefix*257))&65535};
            unsigned num=0,den=0;
            for(unsigned i=0;i<4;++i) {unsigned w=1+count[i][k[i]];num+=w*prob[i][k[i]];den+=w;}
            U cut=(range>>12)*std::clamp(num/den,1u,4095u);
            if(bit) {low+=cut;range-=cut;} else range=cut;
            while(range<(1u<<24)) {range<<=8;shift();}
            int target=bit?1:4095;
            for(unsigned i=0;i<4;++i) {
                auto& q=prob[i][k[i]];int d=target-int(q);
                if(d>0) q=static_cast<unsigned short>(q+(d+31)/32);
                else if(d<0) q=static_cast<unsigned short>(q-(-d+31)/32);
                auto& n=count[i][k[i]];if(n<15) ++n;
            }
            prefix=prefix*2+bit;
        }
        h=((h<<8)|byte)&0xffffff;
    }
    for(unsigned i=0;i<5;++i) shift();
    return out;
}
S dictionary(V data,U count) {
    std::vector<V> tails;
    std::map<V,U> counts;
    std::size_t pos=0;
    for(U i=0;i<count;++i) {
        U n=0;unsigned shift=0;
        while(true) {
            check(pos<data.size() && shift<=21,"bad suffix token");
            unsigned b=static_cast<unsigned char>(data[pos++]);n|=U(b&127)<<shift;
            if(b<128) break;
            shift+=7;
        }
        check(n<=max_note && n<=data.size()-pos,"bad suffix length");
        auto tail=data.substr(pos,static_cast<std::size_t>(n));pos+=static_cast<std::size_t>(n);
        tails.push_back(tail);++counts[tail];
    }
    check(pos==data.size(),"trailing suffix tokens");
    std::vector<V> ranked;
    for(auto& pair:counts)
        if(pair.second>1 && !pair.first.empty() && pair.first.size()<=65536) ranked.push_back(pair.first);
    std::sort(ranked.begin(),ranked.end(),[&](V a,V b) {
        auto x=a.size()*(counts.at(a)-1),y=b.size()*(counts.at(b)-1);
        return x==y?a<b:x>y;
    });
    std::vector<V> entries;std::map<V,U> ids;std::size_t budget=65536;
    for(auto tail:ranked) {
        if(entries.size()==256) break;
        if(tail.size()<=budget) {entries.push_back(tail);ids[tail]=entries.size();budget-=tail.size();}
    }
    if(entries.empty()) return {};
    S out;var(out,entries.size());
    for(auto tail:entries) blob(out,tail);
    for(auto tail:tails) {
        auto it=ids.find(tail);
        if(it==ids.end()) {var(out,0);blob(out,tail);}
        else var(out,it->second);
    }
    return out;
}
EncodedBlock choose(V data,CompressionProfile profile,bool advanced,bool allow_stored=true,bool allow_arithmetic=true) {
    EncodedBlock best{0,S(data)};
    auto offer=[&](unsigned id,S payload) {
        if(!payload.empty() && ((!allow_stored && best.codec==0) || payload.size()<best.payload.size() ||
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
        if(allow_arithmetic && data.size()<=65536) offer(13,arithmetic(data));
    }
    return best;
}
S mixed(V filtered,CompressionProfile profile,bool compact=true) {
    U count=read32(filtered,0);S header,body;
    if(compact) var(header,count);else le(header,count);
    std::size_t p=24;
    for(unsigned i=0;i<5;++i) {
        auto n=read32(filtered,4+4*i);
        check(n>0 && n<=filtered.size()-p,"invalid column length");
        auto raw=filtered.substr(p,static_cast<std::size_t>(n));p+=static_cast<std::size_t>(n);
        auto best=choose(raw,profile,true,true,compact);U intermediate=n;bool dict=false;
        if(i==4) {
            auto transformed=dictionary(raw,count);
            if(!transformed.empty() && transformed.size()<=max_block) {
                auto candidate=choose(transformed,profile,true,true,compact);
                S extra;var(extra,transformed.size());
                if(candidate.payload.size()+extra.size()<best.payload.size()) {
                    best=std::move(candidate);intermediate=transformed.size();dict=true;
                }
            }
        }
        header.push_back(char(best.codec|(dict?128:0)));
        if(compact) {
            var(header,n);if(dict) var(header,intermediate);var(header,best.payload.size());
        } else {
            le(header,n);le(header,intermediate);le(header,best.payload.size());
        }
        body+=best.payload;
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
        if(!filtered.empty() && filtered.size()<=max_block) {
            auto f=choose(filtered,profile,false,false);
            if(f.codec==1 || f.codec==2 || f.codec==3 || f.codec==7 || f.codec==9 || f.codec==13) {
                S prefix;le(prefix,filtered.size());prefix+=f.payload;
                offer(f.codec<=3?f.codec+3:f.codec+1,std::move(prefix));
            }
            if(profile==CompressionProfile::absolute) offer(15,mixed(filtered,profile));
        }
    }
    check(decode_block(best.codec,best.payload,raw.size())==raw,"native encoder roundtrip mismatch");
    return best;
}
std::string encode_block_as(unsigned codec,V raw) {
    check(!raw.empty() && raw.size()<=max_block,"invalid raw block size");
    auto standard=[&](unsigned id,V input)->S {
        switch(id) {
            case 0:return S(input);
            case 1:return deflate_bytes(input,9);
            case 2:return bzip(input,9);
            case 3:return xz(input,6);
            case 7:return zstd(input,9);
            case 9:return rans(input);
            case 12:return context(input);
            case 13:return arithmetic(input);
            default:throw std::runtime_error("unsupported byte encoder");
        }
    };
    S result;
    if(codec==11 || codec==15 || (codec>=4 && codec<=6) || codec==8 || codec==10 || codec==14) {
        auto filtered=filter(raw);
        check(!filtered.empty() && filtered.size()<=max_block,"unavailable column transform");
        if(codec==11 || codec==15) result=mixed(filtered,CompressionProfile::absolute,codec==15);
        else {
            auto payload=standard(codec<=6?codec-3:codec-1,filtered);
            check(!payload.empty(),"codec could not encode filtered input");
            le(result,filtered.size());result+=payload;
        }
    } else result=standard(codec,raw);
    check(!result.empty() && result.size()<=max_block &&
          decode_block(codec,result,raw.size())==raw,"forced codec roundtrip or size mismatch");
    return result;
}

}
