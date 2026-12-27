#include "preset_model.hpp"
#include "predictor_model.hpp"
#include "cross_model.hpp"
#include "raw_lzma.hpp"
#include "context_model.hpp"
#include "ghx/codec.hpp"
#include "note_shape.hpp"
#include "ghx/binary_entropy_research.hpp"
#include "ieee.hpp"
#include <algorithm>
#include <array>
#include <charconv>
#include <cstdint>
#include <cstring>
#include <limits>
#include <stdexcept>
#include <vector>
#include <set>
#include <zlib.h>
#include <bzlib.h>
#include <lzma.h>
#define ZSTD_STATIC_LINKING_ONLY
#include <zstd.h>

namespace ghx {
namespace {
using U = std::uint64_t;
using I = std::int64_t;
using V = std::string_view;
using S = std::string;
void check(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}
struct Cursor {
    V data; std::size_t pos = 0;
    V take(std::size_t n) {
        check(n <= data.size()-pos, "truncated payload");
        auto v = data.substr(pos,n); pos += n; return v;
    }
    unsigned byte() { return static_cast<unsigned char>(take(1)[0]); }
    U little(unsigned n) {
        U x=0; for(unsigned i=0;i<n;++i) x |= U(byte())<<(8*i); return x;
    }
    U var() {
        U x=0;
        for(unsigned i=0;i<10;++i) {
            unsigned b=byte();
            check(i!=9 || b<=1,"oversized varint");
            x|=U(b&127)<<(7*i);
            if(b<128) { check(i==0 || b!=0,"noncanonical varint"); return x; }
        }
        throw std::runtime_error("unterminated varint");
    }
    U small_var() {
        if(pos<data.size()){
            const auto v=static_cast<unsigned char>(data[pos]);
            if(v<128){++pos;return v;}
        }
        return var();
    }
    V blob() { auto n=var(); check(n<=max_note,"oversized field"); return take(std::size_t(n)); }
    bool done() const { return pos==data.size(); }
};
I signed_var(U x) { return x&1 ? -I(x>>1)-1 : I(x>>1); }
I xor_value(I previous,U residual) {
    const U x=U(previous)^residual;
    return (x>>63)?-I(~x)-1:I(x);
}
void put_var(S& s,U x) {
    while(x>=128) { s.push_back(char((x&127)|128)); x>>=7; }
    s.push_back(char(x));
}
void put32(S& s,U x) { for(unsigned i=0;i<4;++i) s.push_back(char((x>>(8*i))&255)); }
I add(I a,I b) {
    check(!(b>0 && a>std::numeric_limits<I>::max()-b) &&
          !(b<0 && a<std::numeric_limits<I>::min()-b),"signed overflow");
    return a+b;
}
S raw_lzma(V data,std::size_t n) {
    check(n>0 && n<=max_block && !data.empty() && data.size()<=max_block,"invalid raw LZMA2 bounds");
    lzma_options_lzma opts{};
    check(!lzma_lzma_preset(&opts,6),"invalid LZMA2 preset");
    opts.dict_size=detail::raw_dictionary(n);
    lzma_filter filters[]={{LZMA_FILTER_LZMA2,&opts},{LZMA_VLI_UNKNOWN,nullptr}};
    S out(n+1,'\0');std::size_t ip=0,op=0;
    auto r=lzma_raw_buffer_decode(filters,nullptr,
        reinterpret_cast<const std::uint8_t*>(data.data()),&ip,data.size(),
        reinterpret_cast<std::uint8_t*>(out.data()),&op,out.size());
    check(r==LZMA_OK && ip==data.size() && op==n,"invalid raw LZMA2 termination");
    out.resize(n);return out;
}
S standard(unsigned codec,V data,std::size_t n) {
    S out(n+1,'\0');
    if(codec==0) { check(data.size()==n,"stored size mismatch"); return S(data); }
    if(codec==1) {
        z_stream z{};
        check(inflateInit(&z)==Z_OK,"zlib init failed");
        z.next_in=reinterpret_cast<Bytef*>(const_cast<char*>(data.data()));
        z.avail_in=static_cast<uInt>(data.size());
        z.next_out=reinterpret_cast<Bytef*>(out.data()); z.avail_out=static_cast<uInt>(out.size());
        auto r=inflate(&z,Z_FINISH);
        bool ok=r==Z_STREAM_END && z.avail_in==0 && z.total_out==n;
        inflateEnd(&z); check(ok,"invalid DEFLATE stream");
    } else if(codec==2) {
        bz_stream z{};
        check(BZ2_bzDecompressInit(&z,0,0)==BZ_OK,"bzip2 init failed");
        z.next_in=const_cast<char*>(data.data()); z.avail_in=static_cast<unsigned>(data.size());
        z.next_out=out.data(); z.avail_out=static_cast<unsigned>(out.size());
        auto r=BZ2_bzDecompress(&z);
        bool ok=r==BZ_STREAM_END && z.avail_in==0 && z.total_out_hi32==0 && z.total_out_lo32==n;
        BZ2_bzDecompressEnd(&z); check(ok,"invalid bzip2 stream");
    } else if(codec==3) {
        std::uint64_t mem=128ull<<20; std::size_t ip=0,op=0;
        auto r=lzma_stream_buffer_decode(&mem,0,nullptr,
            reinterpret_cast<const std::uint8_t*>(data.data()),&ip,data.size(),
            reinterpret_cast<std::uint8_t*>(out.data()),&op,out.size());
        check(r==LZMA_OK && ip==data.size() && op==n,"invalid XZ stream");
    } else if(codec==7) {
        ZSTD_frameHeader header{};
        auto r=ZSTD_getFrameHeader(&header,data.data(),data.size());
        check(r==0 && header.frameType==ZSTD_frame && header.frameContentSize==n &&
              header.windowSize<=max_block && header.dictID==0,"invalid Zstandard parameters");
        check(ZSTD_findFrameCompressedSize(data.data(),data.size())==data.size(),"invalid Zstandard frame length");
        r=ZSTD_decompress(out.data(),n,data.data(),data.size());
        check(!ZSTD_isError(r) && r==n,"invalid Zstandard stream");
    } else throw std::runtime_error("unknown standard codec");
    out.resize(n); return out;
}
S rans(V data,std::size_t n) {
    Cursor c{data}; auto alphabet=c.little(2);
    check(alphabet>=1 && alphabet<=256,"invalid rANS alphabet");
    // The full frequency range is 1..4096. Keep the decode table small.
    struct Slot { std::uint16_t freq,start; unsigned char symbol; };
    std::array<Slot,4096> slots;
    unsigned start=0; int previous=-1;
    for(U i=0;i<alphabet;++i) {
        unsigned b=c.byte(), f=unsigned(c.little(2));
        check(int(b)>previous && f>0 && f<=4096-start,"invalid rANS table");
        std::fill_n(slots.begin()+start,f,Slot{static_cast<std::uint16_t>(f),
                    static_cast<std::uint16_t>(start),static_cast<unsigned char>(b)});
        start+=f; previous=int(b);
    }
    constexpr U low=1u<<23;
    U state=c.little(4);
    check(start==4096 && state>=low && state<256*low,"invalid rANS state");
    if(alphabet==1){
        // Frequency 4096 leaves the state invariant and consumes no bytes.
        check(c.done() && state==low,"invalid rANS terminal state");
        return S(n,char(previous));
    }
    S out(n,'\0');
    for(auto& b:out) {
        unsigned slot=unsigned(state&4095); auto s=slots[slot]; b=char(s.symbol);
        state=U(s.freq)*(state>>12)+slot-s.start;
        while(state<low) state=(state<<8)|c.byte();
    }
    check(c.done() && state==low,"invalid rANS terminal state"); return out;
}
S arithmetic(V data,std::size_t n) {
    Cursor c{data}; check(c.byte()==0,"invalid arithmetic prefix");
    U code=0; for(unsigned i=0;i<4;++i) code=(code<<8)|c.byte();
    U range=0xffffffffu;
    check(code<range,"invalid arithmetic state");
    std::array<std::vector<unsigned short>,4> prob;
    std::array<std::vector<unsigned char>,4> count;
    for(unsigned i=0;i<4;++i) { auto size=i?65536:256; prob[i].assign(size,2048); count[i].assign(size,0); }
    unsigned h=0; S out(n,'\0');
    for(auto& byte:out) {
        unsigned prefix=1;
        for(unsigned bitpos=0;bitpos<8;++bitpos) {
            std::array<unsigned,4> k{prefix,((h&255)<<8)|prefix,
              (((h&65535)*257)^(prefix*251))&65535,
              (((h&65535)*40503)^((h>>16)*509)^(prefix*257))&65535};
            unsigned num=0,den=0;
            for(unsigned i=0;i<4;++i) { unsigned w=1+count[i][k[i]]; num+=w*prob[i][k[i]]; den+=w; }
            unsigned p=std::clamp(num/den,1u,4095u);
            U bound=(range>>12)*p; bool bit=code>=bound;
            if(bit) { code-=bound; range-=bound; } else range=bound;
            while(range<(1u<<24)) { range<<=8; code=(code<<8)|c.byte(); }
            check(code<range,"arithmetic state outside interval");
            int target=bit?1:4095;
            for(unsigned i=0;i<4;++i) {
                auto& q=prob[i][k[i]]; int d=target-int(q);
                if(d>0) q=static_cast<unsigned short>(q+(d+31)/32);
                else if(d<0) q=static_cast<unsigned short>(q-(-d+31)/32);
                auto& seen=count[i][k[i]]; if(seen<15) ++seen;
            }
            prefix=2*prefix+unsigned(bit);
        }
        byte=char(prefix-256); h=((h<<8)|(prefix-256))&0xffffff;
    }
    check(c.done() && code==0,"invalid arithmetic termination"); return out;
}
S high_context(V data,std::size_t n) {
    Cursor c{data}; check(c.byte()==0,"invalid arithmetic prefix");
    U code=0; for(unsigned i=0;i<4;++i) code=(code<<8)|c.byte();
    U range=0xffffffffu;
    check(code<range,"invalid arithmetic state");
    detail::ContextModel model; S out(n,'\0');
    for(auto& byte:out) {
        unsigned prefix=1;
        for(unsigned bitpos=0;bitpos<8;++bitpos) {
            unsigned p=model.predict(prefix);
            U bound=(range>>12)*p; bool bit=code>=bound;
            if(bit) { code-=bound; range-=bound; } else range=bound;
            while(range<(1u<<24)) { range<<=8; code=(code<<8)|c.byte(); }
            check(code<range,"arithmetic state outside interval");
            model.update(unsigned(bit));
            prefix=2*prefix+unsigned(bit);
        }
        byte=char(prefix-256);model.finish(prefix-256);
    }
    check(c.done() && code==0,"invalid arithmetic termination"); return out;
}
S context(V data,std::size_t n) {
    Cursor c{data};
    struct Entry { unsigned codec; U raw,stored; };
    std::array<Entry,17> entries{};
    U sum=0;
    for(auto& e:entries) {
        e={c.byte(),c.little(4),c.little(4)};
        check(e.codec<=1 && e.raw<=n && e.stored<=e.raw &&
              (e.codec?e.raw>0:e.stored==e.raw),"invalid context entry");
        sum+=e.raw;
    }
    check(sum==n && entries[16].raw==1,"invalid context sizes");
    std::array<S,17> streams; std::array<std::size_t,17> positions{};
    for(unsigned i=0;i<17;++i) {
        auto e=entries[i]; V payload=c.take(std::size_t(e.stored));
        streams[i]=e.codec?rans(payload,std::size_t(e.raw)):S(payload);
    }
    check(c.done(),"trailing context bytes");
    S out(n,'\0'); unsigned ctx=16;
    for(auto& b:out) {
        check(positions[ctx]<streams[ctx].size(),"context exhausted");
        b=streams[ctx][positions[ctx]++]; ctx=static_cast<unsigned char>(b)>>4;
    }
    for(unsigned i=0;i<17;++i) check(positions[i]==streams[i].size(),"unused context bytes");
    return out;
}
// Temporary storage is owned by the caller until a complete record has
// been appended. Coefficients have at most 19 digits and scales at most 12.
// Render sixteen ASCII digits in four independent groups. On little-endian
// machines a 15-digit coefficient with 3..7 whole digits needs only one word
// shift to replace its leading zero with the decimal point.
#if defined(_WIN32) || (defined(__BYTE_ORDER__) && __BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__)
constexpr auto pairs=[](){
    std::array<unsigned,100> result{};
    for(unsigned i=0;i<100;++i)result[i]=unsigned('0'+i/10)|(unsigned('0'+i%10)<<8);
    return result;
}();
inline U eight_digits(unsigned n) {
    auto high=n/10000,low=n%10000;
    return U(pairs[high/100]) | (U(pairs[high%100])<<16) |
           (U(pairs[low/100])<<32) | (U(pairs[low%100])<<48);
}
inline bool fast_stamp(char* out,I value,unsigned scale) {
    if(scale<8 || scale>12 || value<100000000000000LL || value>=1000000000000000LL)return false;
    const unsigned shift=8*(15-scale);
    const auto mask=(U(1)<<shift)-1;
    auto lo=eight_digits(unsigned(U(value)/100000000));
    auto hi=eight_digits(unsigned(U(value)%100000000));
    lo=((lo>>8)&mask) | (U('.')<<shift) | (lo&~(mask|(U(255)<<shift)));
    std::memcpy(out,&lo,8);
    std::memcpy(out+8,&hi,8);
    return true;
}
#else
inline bool fast_stamp(char*,I,unsigned) {return false;}
#endif
struct NumberText {
    // Reserve room for the literal tag and its one-byte length. Even the
    // longest bounded coefficient and its decimal point fit in 32 bytes.
    char storage[2+32];
    V format(I value,unsigned scale) {
        auto text=storage+2;
        if(!scale && value>=0 && value<10){
            text[0]=char('0'+value);
            return V(text,1);
        }
        char* start=text;
        if(value<0)*start++='-';
        auto result=std::to_chars(start,storage+sizeof storage,value<0?-value:value);
        check(result.ec==std::errc{},"numeric spelling overflow");
        char* end=result.ptr;
        if(scale){
            auto digits=static_cast<unsigned>(end-start);
            const auto padding=digits<=scale?scale+1-digits:0;
            if(padding){
                std::move_backward(start,end,end+padding);
                std::fill_n(start,padding,'0');
                end+=padding;
            }
            std::move_backward(end-scale,end,end+1);
            *(end-scale)='.';
            ++end;
        }
        return V(text,static_cast<std::size_t>(end-text));
    }
    V literal(I value,unsigned scale) {
        auto token=format(value,scale);
        storage[0]=13;
        storage[1]=static_cast<char>(token.size());
        return V(storage,2+token.size());
    }
};
struct Predictor {
    unsigned order; std::array<I,13> last{},gap{};
    bool has_literal=false,has_fraction=false;
    V decode(Cursor& c,NumberText& buffer) {
        unsigned scale=c.byte();
        if(scale==13){has_literal=true;return c.blob();}
        has_fraction|=scale!=0;
        check(scale<=12,"invalid numeric scale");
        I prediction=order==0?0:order==1?last[scale]:last[scale]+gap[scale];
        I value=add(prediction,signed_var(c.var()));
        check(value>=-1000000000000000000LL && value<=1000000000000000000LL,"numeric coefficient out of bounds");
        gap[scale]=value-last[scale]; last[scale]=value;
        return buffer.format(value,scale);
    }
};
struct HighPredictor {
    Cursor cur;unsigned mode,order=0;U row=0;
    std::array<detail::History,208> state{};
    explicit HighPredictor(V data,bool context=true):cur{data},mode(cur.byte()){
        check(mode<=11 && (context || mode<5 || mode==10),"invalid predictor mode");
    }
    S next(V lane={}){
        if(row++%128==0){order=mode>=10?cur.byte():mode%5;check(order<=4,"invalid predictor order");}
        auto scale=cur.byte();
        if(scale==13)return S(cur.blob());
        check(scale<=12,"invalid predictor scale");
        auto& history=state[detail::context(lane,scale,(mode>=5 && mode<=9)||mode==11)];
        I value=detail::reconstruct(history.predict(order),cur.var());history.push(value);
        S token=std::to_string(value<0?-value:value);
        if(token.size()<=scale)token.insert(0,scale+1-token.size(),'0');
        if(scale)token.insert(token.size()-scale,1,'.');
        if(value<0)token.insert(token.begin(),'-');
        return token;
    }
};
S record_dictionary(V data,std::size_t expected){
    Cursor outer{data};auto mode=outer.byte(),codec=outer.byte();auto n=outer.little(4);
    check(mode<=1 && (codec==0 || codec==1 || codec==21) && n>=8 && n<=max_block && !outer.done(),"invalid record dictionary header");
    auto stored=outer.take(data.size()-outer.pos);
    S body=codec==21?raw_lzma(stored,static_cast<std::size_t>(n)):standard(codec,stored,static_cast<std::size_t>(n));
    Cursor cur{body};U rows=cur.little(4),distinct=cur.little(4);
    check(distinct>0 && distinct<=rows && rows<=expected/9,"invalid dictionary counters");
    std::vector<V> entries;std::set<V> unique;
    for(U i=0;i<distinct;++i){
        auto len=cur.little(4);U prefix=mode==0?4:0;
        check(len>prefix && len<=max_note+prefix,"invalid dictionary entry length");
        auto key=cur.take(static_cast<std::size_t>(len));check(unique.insert(key).second,"duplicate dictionary entry");
        entries.push_back(key);
    }
    if(!mode){
        // Joint entries already have exactly the space for a serialized
        // record. Swap the length and section once, after all key checks.
        unique.clear();
        for(auto& key:entries){
            auto record=body.data()+(key.data()-body.data())-4;
            std::copy_n(key.data(),4,record);
            const auto size=key.size()-4;
            for(unsigned j=0;j<4;++j)record[4+j]=char((size>>(8*j))&255);
            key=V(record,key.size()+4);
        }
    }
    V sections=mode==1?cur.take(static_cast<std::size_t>(rows*4)):V{};
    unsigned w=1;while((U(1)<<w)<distinct)++w;
    auto ids=cur.take(static_cast<std::size_t>((rows*w+7)/8));check(cur.done(),"trailing dictionary bytes");
    Cursor codes{ids};U acc=0,next=0;unsigned used=0;S out;out.reserve(expected);
    for(U i=0;i<rows;++i){
        while(used<w){acc|=U(codes.byte())<<used;used+=8;}
        U id=acc&((U(1)<<w)-1);acc>>=w;used-=w;
        check(id<distinct && id<=next,"invalid dictionary identifier");
        if(id==next)++next;
        auto key=entries[static_cast<std::size_t>(id)];
        check(key.size()+(mode?8:0)<=expected-out.size(),"dictionary output limit");
        if(mode){
            out.append(sections.substr(static_cast<std::size_t>(4*i),4));
            put32(out,key.size());
        }
        out.append(key);
    }
    check(!acc && codes.done() && next==distinct && out.size()==expected,"dictionary extent, padding or usage mismatch");
    return out;
}
S predictor_columns(V data,std::size_t n){
    Cursor c{data};auto rows=c.var();check(rows>0 && rows<=n/8,"invalid predictor rows");
    struct Entry{unsigned codec;U raw,stored;};std::array<Entry,5> entries{};
    U total=0;
    for(auto& e:entries){
        e={c.byte(),c.var(),c.var()};
        check(e.codec<=3 && e.raw>=rows && e.raw<=max_block && e.stored>0 && e.stored<=e.raw,"invalid predictor entry");
        total+=e.raw;check(total<=max_block,"predictor columns exceed limit");
    }
    std::array<S,5> cols;
    for(unsigned j=0;j<5;++j){auto e=entries[j];cols[j]=standard(e.codec,c.take(static_cast<std::size_t>(e.stored)),static_cast<std::size_t>(e.raw));}
    check(c.done(),"trailing predictor data");
    Cursor section{cols[0]},tail{cols[4]};
    HighPredictor time(cols[1]),lane(cols[2],false),sustain(cols[3]);
    S out;out.reserve(n);I sec=0;
    for(U i=0;i<rows;++i){
        sec=add(sec,signed_var(section.var()));check(sec>=0 && U(sec)<=0xffffffffu,"invalid predictor section");
        auto l=lane.next(),t=time.next(l),d=sustain.next(l);auto extra=tail.blob();
        check(extra.empty() || extra.front()==',',"invalid predictor suffix");
        auto size=4+t.size()+l.size()+d.size()+extra.size();
        check(size<=max_note && out.size()+8+size<=n,"predictor output limit");
        put32(out,U(sec));put32(out,size);out+="["+t+","+l+","+d;out.append(extra);out+=']';
    }
    check(out.size()==n && section.done() && tail.done() && time.cur.done() && lane.cur.done() && sustain.cur.done(),"predictor extent mismatch");
    return out;
}
// Common triples with integer deltas and no suffix can be reconstructed
// without writing temporary string columns and parsing them a second time.
// An unsupported scale, method or chunk falls back to the full decoder.
struct IntegerField {
    Cursor stream{};
    unsigned order=0,method=0,width=0,bits=0,used=0;
    I previous=0,gap=0,factor=1,limit=1000000000000000000LL;
    bool binary=false;
    bool init(V data,unsigned prediction,bool transformed){
        stream={data};
        binary=transformed;
        order=prediction;
        if(!binary)return !data.empty() && data[0]==0;
        if(stream.byte()!=0 || stream.byte()!=0)return false;
        order=stream.byte();
        method=stream.byte();
        const auto scale_factor=stream.var();
        if(order>3 || (method!=0 && method!=2) || !scale_factor || scale_factor>U(limit))return false;
        factor=static_cast<I>(scale_factor);
        limit/=factor;
        return true;
    }
    bool byte_plane(std::size_t rows) const {
        if(!binary || factor!=1 ||
           stream.data.size()-stream.pos!=rows+(rows+127)/128)return false;
        // init accepts only packed bits (0) and byte planes (2).
        const char marker=method==2?1:8;
        for(auto p=stream.pos;p<stream.data.size();p+=129)
            if(stream.data[p]!=marker)return false;
        return true;
    }
    I next_byte(std::size_t row){
        // The entire extent and each chunk width were checked before the
        // loop. With at most max_block/8 steps, even accumulating signed
        // second differences of a byte stays below 10^15 in magnitude.
        auto b=static_cast<unsigned char>(stream.data[stream.pos+1+row+row/128]);
        I value=order==3 ? (previous^I(b)) :
            signed_var(b)+(order==0?0:order==1?previous:previous+gap);
        gap=value-previous;
        previous=value;
        return value;
    }
    bool next(std::size_t row,I& number){
        U residual;
        if(!binary){
            if(stream.byte()!=0)return false;
            residual=stream.var();
        }else{
            if(row%128==0){
                check(bits==0,"nonzero integer plane padding");
                used=0;
                width=stream.byte();
                if(method==2)width*=8;
                // Packed little-endian whole bytes can include a wide
                // starting timestamp. Wider byte planes are transposed.
                if(width>8 && (method==2 || width>64 || width%8))return false;
            }
            if(width==8)residual=stream.byte();
            else if(width>8)residual=stream.little(width/8);
            else{
                if(used<width){bits|=stream.byte()<<used;used+=8;}
                residual=bits&((1u<<width)-1);
                bits>>=width;used-=width;
            }
        }
        I value=order==3 ? xor_value(previous,residual) :
            add(order==0?0:order==1?previous:previous+gap,signed_var(residual));
        check(value>=-limit && value<=limit,"integer coefficient out of bounds");
        gap=value-previous;
        previous=value;
        number=value*factor;
        return true;
    }
};
template<bool byte_planes>
S integer_rows(std::array<IntegerField,3>& fields,std::size_t rows,std::size_t expected,U expanded){
    // One scratch record of slack allows direct formatting even on a
    // malformed final extent. Three signed integers need at most 64 bytes.
    S out(expected+64,'\0');
    std::size_t offset=0;
    for(std::size_t row=0;row<rows;++row){
        check(expected-offset>=8,"short integer record header");
        auto note=out.data()+offset+8;
        auto dest=note;
        *dest++='[';
        for(auto& field:fields){
            I value;
            if constexpr(byte_planes)value=field.next_byte(row);
            else if(!field.next(row,value))return {};
            auto begin=dest;
            if(value>=0 && value<10)*dest++=char('0'+value);
            else{
                auto number=std::to_chars(dest,note+64,value);
                check(number.ec==std::errc{},"integer spelling overflow");
                dest=number.ptr;
            }
            // In the full decoder each binary token becomes a literal
            // with a tag and a one-byte length. Preserve that same cap.
            if(field.binary)expanded+=2+static_cast<std::size_t>(dest-begin);
            *dest++=',';
        }
        dest[-1]=']';
        const auto size=static_cast<std::size_t>(dest-note);
        check(size+8<=expected-offset && expanded<=max_block,"integer record extent");
        // Section zero, a one-byte length and three high zero bytes.
        out[offset+4]=static_cast<char>(size);
        offset+=8+size;
    }
    if constexpr(!byte_planes){
        for(const auto& field:fields)
            check(field.stream.done() && !field.bits,"trailing integer data or padding");
    }
    check(offset==expected,"integer output extent");
    out.resize(expected);
    return out;
}
S integer_triples(const std::array<V,5>& columns,std::size_t rows,std::size_t expected,
                  std::array<bool,3> binary={}) {
    if(rows<128 || columns[0].size()!=rows || columns[4].size()!=rows ||
       columns[0].find_first_not_of('\0')!=V::npos || columns[4].find_first_not_of('\0')!=V::npos)
        return {};
    std::array<IntegerField,3> fields{};
    U expanded=24+2*rows;
    for(unsigned i=0;i<3;++i){
        if(!fields[i].init(columns[i+1],2-i,binary[i]))return {};
        if(!binary[i])expanded+=columns[i+1].size();
    }
    if(std::all_of(fields.begin(),fields.end(),[&](const auto& f){return f.byte_plane(rows);}))
        return integer_rows<true>(fields,rows,expected,expanded);
    return integer_rows<false>(fields,rows,expected,expanded);
}
// Common ordinary tap rows can be written straight to the output. Test
// all the fixed fields before consuming anything so a literal, a hold or
// a multi-byte lane can resume the same predictors in the general path.
inline bool restore_tap(std::array<Cursor,5>& c,Predictor& t,Predictor& l,
                        I& section,S& out,std::size_t& written) {
    auto& lanes=c[2];
    auto& holds=c[3];
    if(lanes.data.size()-lanes.pos<2 || holds.data.size()-holds.pos<2 ||
       c[4].done() || c[1].done() || out.size()-written<40)return false;
    const auto* lane=lanes.data.data()+lanes.pos;
    const auto* hold=holds.data.data()+holds.pos;
    auto delta=static_cast<unsigned char>(lane[1]);
    if(lane[0] || delta>=128 || hold[0] || hold[1] || c[4].data[c[4].pos])return false;
    auto key=l.last[0]+signed_var(delta);
    auto scale=static_cast<unsigned char>(c[1].data[c[1].pos]);
    if(U(key)>9 || scale>12)return false;
    section=add(section,signed_var(c[0].small_var()));
    check(U(section)<=0xffffffffu,"invalid section");
    ++c[1].pos;
    auto stamp=add(t.last[scale]+t.gap[scale],signed_var(c[1].small_var()));
    check(stamp>=-1000000000000000000LL && stamp<=1000000000000000000LL,"invalid tap coefficient");
    t.gap[scale]=stamp-t.last[scale];
    t.last[scale]=stamp;
    l.last[0]=key; // first-order lanes do not use gap
    lanes.pos+=2;
    holds.pos+=2; // order zero, no prediction state
    ++c[4].pos;
    auto dest=out.data()+written;
    dest[8]='[';
    // At most 21 bytes for the time, then five bytes for the remaining fields.
    std::size_t width=16;
    if(!fast_stamp(dest+9,stamp,scale)){
        NumberText text;
        auto token=text.format(stamp,scale);
        width=token.size();
        std::memcpy(dest+9,token.data(),width);
    }
    const auto size=width+6;
    for(unsigned j=0;j<4;++j){
        dest[j]=char((U(section)>>(8*j))&255);
        dest[j+4]=char((size>>(8*j))&255);
    }
    auto suffix=dest+9+width;
    suffix[0]=',';suffix[1]=char('0'+key);suffix[2]=',';suffix[3]='0';suffix[4]=']';
    written+=8+size;
    return true;
}
S restore(U rows,const std::array<V,5>& views,std::size_t n,int cross=-1,bool extended=false,
          detail::DecodedShape* shape=nullptr,bool binary_time=false) {
    check(rows>0 && rows<=n/8,"invalid row count");
    std::array<Cursor,5> c{};
    U total=24;
    for(unsigned i=0;i<5;++i) {
        check(views[i].size()>=rows,"short column"); c[i]={views[i]}; total+=views[i].size();
    }
    check(total<=max_block,"oversized columns");
    if(cross<0){
        auto direct=integer_triples(views,static_cast<std::size_t>(rows),n);
        if(!direct.empty()){
            if(shape)*shape={static_cast<std::size_t>(rows),true};
            return direct;
        }
    }
    Predictor t{2}, l{1}, s{0};
    // Ordinary columns do not need the per-lane predictor tables.
    const unsigned contexts=cross<0?0u:extended?256u:16u;
    std::vector<Predictor> times(contexts),sustains(contexts);
    unsigned prior=0;
    for(unsigned j=0;j<contexts;++j){times[j].order=1+(cross&1);sustains[j].order=(cross>>1)&1;}
    S out(n,'\0'); std::size_t written=0; I section=0;
    bool plain_tail=true;
    for(U i=0;i<rows;++i) {
        if(cross<0 && restore_tap(c,t,l,section,out,written))continue;
        section=add(section,signed_var(c[0].var()));
        check(section>=0 && U(section)<=0xffffffffu,"invalid section");
        auto tail=c[4].blob();
        check(tail.empty() || tail.front()==',',"invalid suffix");
        plain_tail=plain_tail && (tail.empty() || tail==",null" || tail==",0");
        NumberText stamp,key,hold;
        auto lane=l.decode(c[2],key);
        unsigned ctx=0;
        if(cross>=0){
            ctx=extended?detail::combined_context(lane,tail,prior,unsigned(cross)):detail::lane_context(lane,15);
            prior=detail::lane_context(lane,15);
        }
        auto time=(cross<0?t:times[ctx]).decode(c[1],stamp);
        auto sustain=(cross<0?s:sustains[ctx]).decode(c[3],hold);
        const auto size=4+time.size()+lane.size()+sustain.size()+tail.size();
        // Check the whole unit record before writing into the fixed output.
        check(size<=max_note && 8+size<=n-written,"restored length exceeds bound");
        auto dest=out.data()+written;
        for(unsigned j=0;j<4;++j){
            dest[j]=char((U(section)>>(8*j))&255);
            dest[4+j]=char((size>>(8*j))&255);
        }
        dest+=8;
        *dest++='[';
        dest=std::copy(time.begin(),time.end(),dest);
        *dest++=',';
        dest=std::copy(lane.begin(),lane.end(),dest);
        *dest++=',';
        dest=std::copy(sustain.begin(),sustain.end(),dest);
        dest=std::copy(tail.begin(),tail.end(),dest);
        *dest=']';
        written+=8+size;
    }
    for(auto& stream:c) check(stream.done(),"trailing column data");
    check(written==n,"restored size mismatch");
    // All nonliteral fields came from range-checked coefficients. A packed
    // timestamp column also creates its own literals in binary_numeric().
    // One unproven field anywhere sends the whole block to JSON validation.
    if(shape && cross<0)
        shape->generated_json=plain_tail && !l.has_literal && !l.has_fraction &&
                              !s.has_literal && (!t.has_literal || binary_time);
    return out;
}
S restore_filtered(V data,std::size_t n,detail::DecodedShape& shape) {
    Cursor c{data}; U rows=c.little(4); std::array<U,5> sizes{};
    for(auto& size:sizes) size=c.little(4);
    std::array<V,5> views{};
    for(unsigned i=0;i<5;++i) views[i]=c.take(std::size_t(sizes[i]));
    check(c.done(),"trailing filtered data"); return restore(rows,views,n,-1,false,&shape);
}
S dictionary(V data,U rows,std::size_t n) {
    Cursor c{data}; U count=c.var();
    check(count>=1 && count<=256 && rows<=n,"invalid dictionary count");
    std::vector<V> entries; U bytes=0;
    for(U i=0;i<count;++i) {
        auto entry=c.blob(); bytes+=entry.size();
        check(!entry.empty() && entry.front()==',' && bytes<=65536 &&
              std::find(entries.begin(),entries.end(),entry)==entries.end(),"invalid dictionary entry");
        entries.push_back(entry);
    }
    S out; out.reserve(n);
    for(U i=0;i<rows;++i) {
        U index=c.var(); check(index<=count,"invalid dictionary index");
        V tail=index?entries[std::size_t(index-1)]:c.blob();
        check(tail.empty() || tail.front()==',',"invalid suffix");
        put_var(out,tail.size());
        check(out.size()<=n && tail.size()<=n-out.size(),"dictionary output exceeds bound");
        out.append(tail);
    }
    check(c.done() && out.size()==n,"invalid dictionary termination"); return out;
}
bool subcodec(unsigned id) { return id==0 || id==1 || id==2 || id==3 || id==7 || id==9 || id==12 || id==13; }
S mixed(V data,std::size_t n,bool compact) {
    Cursor c{data}; U rows=compact?c.var():c.little(4);
    check(rows>0 && rows<=n/8,"invalid mixed row count");
    struct Entry { unsigned flags; U raw,intermediate,stored; };
    std::array<Entry,5> entries{}; U total=24;
    for(unsigned i=0;i<5;++i) {
        auto& e=entries[i]; e.flags=c.byte();
        e.raw=compact?c.var():c.little(4);
        e.intermediate=compact?((e.flags&128)?c.var():e.raw):c.little(4);
        e.stored=compact?c.var():c.little(4);
        check(subcodec(e.flags&127) && e.raw>=rows && e.raw<=max_block &&
              e.stored>0 && e.stored<=e.intermediate && e.intermediate<=max_block &&
              ((e.flags&128)?i==4:e.raw==e.intermediate),"invalid mixed column");
        total+=e.raw;
    }
    check(total<=max_block,"mixed output exceeds limit");
    std::array<S,5> columns; std::array<V,5> views;
    for(unsigned i=0;i<5;++i) {
        auto e=entries[i];
        auto payload=decode_block(e.flags&127,c.take(std::size_t(e.stored)),std::size_t(e.intermediate));
        columns[i]=(e.flags&128)?dictionary(payload,rows,std::size_t(e.raw)):std::move(payload);
        views[i]=columns[i];
    }
    check(c.done(),"trailing mixed data"); return restore(rows,views,n);
}
std::vector<U> unpatch(Cursor& c,U count,unsigned width) {
    check(width<=64,"invalid patched width");
    std::vector<U> result(static_cast<std::size_t>(count),0);
    unsigned acc=0,used=0;
    for(auto& value:result)for(unsigned b=0;b<width;++b) {
        if(!used){acc=c.byte();used=8;}
        value|=U(acc&1)<<b;acc>>=1;--used;
    }
    check(!acc,"invalid patched padding");
    auto exceptions=c.var();
    check(exceptions<=count && (width<64 || exceptions==0),"invalid exception count");
    U position=0; // one-based
    for(U i=0;i<exceptions;++i) {
        auto gap=c.var(),high=c.var();
        check(gap && gap<=count-position && high && high<=(std::numeric_limits<U>::max()>>width),"invalid residual patch");
        position+=gap;result[static_cast<std::size_t>(position-1)]|=high<<width;
    }
    return result;
}
S binary_numeric(V data,U rows,bool patched=false) {
    Cursor c{data};
    unsigned scale=c.byte(),style=c.byte(),order=c.byte(),method=c.byte();
    check(scale<=12 && style<=2 && order<=3 && method<=(patched?3u:2u),"invalid binary numeric header");
    U factor=c.var();check(factor>=1 && factor<=1000000000000000000ULL,"invalid common factor");
    unsigned fixed=style==1?c.byte():0;
    V scales=style==2?c.take(static_cast<std::size_t>((rows+1)/2)):V{};
    check(style!=2 || rows%2==0 || static_cast<unsigned char>(scales.back())<16,"nonzero scale padding");
    S out;I previous=0,gap=0;
    // Long decimal columns otherwise repeatedly copy the expanded prefix.
    // Limit the speculative part of the reservation to the auto block target.
    const auto minimum=static_cast<std::size_t>(rows)*3;
    const auto estimate=static_cast<std::size_t>(rows)*(scale+10);
    out.reserve(scale?std::max(minimum,std::min<std::size_t>(estimate,2u<<20)):minimum);
    for(U base=0;base<rows;base+=128) {
        auto n=std::min<U>(128,rows-base);unsigned width=c.byte();
        check(width<=((method==0 || method==3)?64u:method==1?63u:8u),"invalid binary width");
        auto patches=method==3?unpatch(c,n,width):std::vector<U>{};
        V planes=method==2?c.take(static_cast<std::size_t>(n*width)):V{};
        unsigned acc=0,used=0;
        auto bit=[&]() {
            if(!used) {acc=c.byte();used=8;}
            unsigned b=acc&1;acc>>=1;--used;return b;
        };
        auto read_bits=[&](unsigned k) {
            U x=0;
            for(unsigned i=0;i<k;){
                if(!used){acc=c.byte();used=8;}
                const unsigned take=std::min(used,k-i);
                x|=U(acc&((1u<<take)-1))<<i;
                acc>>=take;used-=take;i+=take;
            }
            return x;
        };
        for(U j=0;j<n;++j) {
            U residual=0;
            if(method==3)residual=patches[static_cast<std::size_t>(j)];
            else if(method==0) residual=read_bits(width);
            else if(method==2) {
                for(unsigned b=0;b<width;++b) residual|=U(static_cast<unsigned char>(planes[b*n+j]))<<(8*b);
            } else {
                U q=0;while(!bit()) {++q;check(q<=127,"Rice quotient exceeds limit");}
                check(q<=(std::numeric_limits<U>::max()>>width),"Rice residual overflow");
                residual=(q<<width)|read_bits(width);
            }
            I value;
            if(order==3) {
                value=xor_value(previous,residual);
            } else {
                I prediction=order==0?0:order==1?previous:previous+gap;
                value=add(prediction,signed_var(residual));
            }
            check(value>=-1000000000000000000LL && value<=1000000000000000000LL,"binary coefficient out of range");
            gap=value-previous;previous=value;
            check(U(value<0?-value:value)<=1000000000000000000ULL/factor,"scaled coefficient exceeds limit");
            value*=I(factor);
            unsigned s=style==0?scale:style==1?fixed:
                (static_cast<unsigned char>(scales[(base+j)/2])>>(4*((base+j)%2)))&15;
            check(s<=scale,"invalid original scale");
            if(style==0) {while(s && value%10==0) {value/=10;--s;}}
            else for(unsigned k=s;k<scale;++k) {
                check(value%10==0,"inexact original scale");value/=10;
            }
            NumberText buffer;
            auto literal=buffer.literal(value,s);
            check(out.size()+literal.size()<=max_block,"expanded numeric column exceeds limit");
            out+=literal;
        }
        check(!acc,"nonzero binary padding");
    }
    check(c.done(),"trailing binary numeric bytes");return out;
}
S ieee_numeric(V data,U rows,bool patched=false) {
    Cursor c{data};
    unsigned style=c.byte(),predictor=c.byte(),method=c.byte();
    check(style<=1 && predictor<=3 && method<=(patched?4u:3u),"invalid IEEE header");
    U previous=0,gap=0;S out;
    for(U base=0;base<rows;base+=128) {
        U n=std::min<U>(128,rows-base);
        unsigned m=method==3?c.byte():method;
        check(m<=2 || (method==4 && m==4),"invalid adaptive IEEE method");
        unsigned width=(m<2 || m==4)?c.byte():0;
        check(width<=((m==0 || m==4)?64u:8u),"invalid IEEE width");
        auto patches=m==4?unpatch(c,n,width):std::vector<U>{};
        V plane=m==1?c.take(std::size_t(n*width)):V{};
        unsigned acc=0,used=0;
        auto bit=[&]() {
            if(!used){acc=c.byte();used=8;}
            unsigned b=acc&1;acc>>=1;--used;return b;
        };
        for(U j=0;j<n;++j) {
            U residual=0;
            if(m==4)residual=patches[static_cast<std::size_t>(j)];
            else if(m==0)for(unsigned b=0;b<width;++b)residual|=U(bit())<<b;
            else if(m==1)for(unsigned b=0;b<width;++b)residual|=U(static_cast<unsigned char>(plane[b*n+j]))<<(8*b);
            else residual=c.var();
            U word=predictor==0?residual:predictor==1?(residual^previous):
                predictor==2?previous+residual:previous+gap+residual;
            gap=word-previous;previous=word;
            auto token=ieee::render(word,style);
            check(out.size()+token.size()+3<=max_block,"expanded IEEE column exceeds limit");
            out.push_back(13);put_var(out,token.size());out+=token;
        }
        check(!acc,"nonzero IEEE padding");
    }
    check(c.done(),"trailing IEEE column");return out;
}
S entropy_numeric(V data,U rows,bool high=false,bool compact=false) {
    Cursor c{data};
    unsigned style=c.byte(),predictor=c.byte(),shift=c.byte(),planes=c.byte();
    check(style<=1 && predictor<=5 && shift<=63 && planes<=(71-shift)/8,"invalid entropy header");
    std::vector<U> residual(static_cast<std::size_t>(rows),0);
    for(unsigned p=0;p<planes;++p) {
        unsigned w=c.byte();if(!w)continue;
        check(w<=8,"invalid entropy plane width");
        unsigned codec=c.byte();U stored=c.var(),n=(rows*w+7)/8;
        check((codec==0 || codec==1 || codec==7 || codec==9 || codec==12 || (high && codec==20) || (compact && codec==21)) && stored>0 && stored<=n && n<=max_block,
              "invalid entropy plane framing");
        auto payload=c.take(std::size_t(stored));
        auto raw=codec==20?high_context(payload,std::size_t(n)):codec==21?raw_lzma(payload,std::size_t(n)):decode_block(codec,payload,std::size_t(n));
        unsigned acc=0,used=0;std::size_t j=0;
        for(auto& r:residual) {
            while(used<w){acc|=unsigned(static_cast<unsigned char>(raw[j++]))<<used;used+=8;}
            U v=acc&((1u<<w)-1);acc>>=w;used-=w;
            unsigned offset=shift+8*p;
            check(v<=(std::numeric_limits<U>::max()>>offset),"entropy residual overflow");
            r|=v<<offset;
        }
        check(!acc && j==raw.size(),"invalid entropy padding");
    }
    check(c.done(),"trailing entropy stream");
    U previous=0,gap=0;S out;
    for(auto r:residual) {
        if(predictor>=4)r=(r>>1)^(r&1?std::numeric_limits<U>::max():0);
        U word=predictor==0?r:predictor==1?r^previous:
            (predictor==2 || predictor==4)?previous+r:previous+gap+r;
        gap=word-previous;previous=word;
        auto token=ieee::render(word,style);
        check(out.size()+token.size()+3<=max_block,"expanded entropy column exceeds limit");
        out.push_back(13);put_var(out,token.size());out+=token;
    }
    return out;
}
S preset_rans(V data,std::size_t n) {
    Cursor c{data};auto model=c.byte();check(model<8,"unknown preset model");
    struct Slot {unsigned symbol,freq,start;};
    std::array<Slot,4096> slots{};unsigned start=0;
    for(unsigned b=0;b<256;++b){
        auto f=detail::preset_models()[model][b];
        std::fill_n(slots.begin()+start,f,Slot{b,f,start});start+=f;
    }
    constexpr U low=1u<<23;U state=c.little(4);
    check(start==4096 && state>=low && state<256*low,"invalid preset state");
    S out(n,'\0');
    for(auto& b:out){
        unsigned index=unsigned(state&4095);auto slot=slots[index];b=char(slot.symbol);
        state=U(slot.freq)*(state>>12)+index-slot.start;
        while(state<low)state=(state<<8)|c.byte();
    }
    check(c.done() && state==low,"invalid preset termination");return out;
}
S binary_columns(V data,std::size_t n,detail::DecodedShape& shape,unsigned max_mode=1,bool high=false,bool compact=false,bool patched=false,bool compact_header=false,bool preset=false) {
    Cursor c{data};U rows=c.var();
    check(rows>0 && rows<=n/8,"invalid binary row count");
    struct Entry {unsigned mode,codec;U length,stored;};
    std::array<Entry,5> entries{};
    for(unsigned i=0;i<5;++i) {
        auto& e=entries[i];
        if(compact_header){
            auto flag=c.byte();e.mode=(flag>>5)&3;e.codec=flag&31;
            bool same=(flag&128)!=0;
            if(i<4)e.stored=c.var();
            if(!same)e.length=c.var();
            if(i==4){
                U previous=0;
                for(unsigned j=0;j<4;++j)previous+=entries[j].stored;
                check(previous<=data.size()-c.pos,"invalid compact directory extent");
                e.stored=data.size()-c.pos-previous;
            }
            if(same)e.length=e.stored;
            check((same || e.length!=e.stored) && (e.codec!=0 || e.length==e.stored),"noncanonical compact length");
        }else{e.mode=c.byte();e.codec=c.byte();e.length=c.var();e.stored=c.var();}
        check(e.mode<=max_mode && (!e.mode || (i>=1 && i<=3)) && (subcodec(e.codec) || (high && e.codec==20) || (compact && e.codec==21) || (preset && e.codec==26)) &&
              e.stored>0 && e.stored<=e.length && e.length<=max_block,"invalid binary directory");
    }
    std::array<S,5> columns;std::array<V,5> views;U total=24;
    // Buffer the transformed streams together only for the bounded
    // five-column shape. Other streams expand one at a time as before.
    U size=0;
    for(const auto& e:entries)size+=e.length;
    bool planes=rows>=128 && size<=max_block && entries[0].length==rows && entries[4].length==rows;
    for(unsigned i=1;i<=3;++i)planes=planes && entries[i].mode<=1;
    auto expand=[&](unsigned i){
        auto mode=entries[i].mode;
        auto& raw=columns[i];
        if(mode==3)raw=entropy_numeric(raw,rows,high,compact);
        else if(mode==2)raw=ieee_numeric(raw,rows,patched);
        else if(mode)raw=binary_numeric(raw,rows,patched);
        views[i]=raw;
        total+=raw.size();check(total<=max_block,"expanded binary columns exceed limit");
    };
    for(unsigned i=0;i<5;++i) {
        auto e=entries[i];
        auto payload=c.take(static_cast<std::size_t>(e.stored));
        columns[i]=e.codec==20?high_context(payload,static_cast<std::size_t>(e.length)):e.codec==21?raw_lzma(payload,static_cast<std::size_t>(e.length)):e.codec==26?preset_rans(payload,static_cast<std::size_t>(e.length)):decode_block(e.codec,payload,static_cast<std::size_t>(e.length));
        if(planes)views[i]=columns[i];
        else expand(i);
    }
    check(c.done(),"trailing binary directory");
    if(planes){
        auto direct=integer_triples(views,static_cast<std::size_t>(rows),n,
            {entries[1].mode==1,entries[2].mode==1,entries[3].mode==1});
        if(!direct.empty()){shape={static_cast<std::size_t>(rows),true};return direct;}
        // Declining the integer fast path is not a format rejection.
        // The general packed decoder handles all widths from 0 to 64.
        for(unsigned i=0;i<5;++i)expand(i);
    }
    // Only mode 1 runs the checked integer/fixed-point expander. Mode 0
    // may carry arbitrary literal bytes even when another field is packed.
    return restore(rows,views,n,-1,false,&shape,entries[1].mode==1);
}
S cross_columns(V data,std::size_t n,bool extended=false) {
    Cursor c{data};unsigned mode=c.byte();U rows=c.var(),total=24;
    check(mode<=(extended?15u:3u) && rows>0 && rows<=n/8,"invalid cross-field header");
    struct Entry {unsigned codec;U length,stored;};
    std::array<Entry,5> entries{};
    for(auto& e:entries) {
        e.codec=c.byte();e.length=c.var();e.stored=c.var();
        check(subcodec(e.codec) && e.stored>0 && e.stored<=e.length && e.length<=max_block && rows<=e.length,
              "invalid cross-field directory");
        total+=e.length;check(total<=max_block,"oversized cross-field columns");
    }
    std::array<S,5> columns;std::array<V,5> views;
    for(unsigned i=0;i<5;++i){
        auto e=entries[i];columns[i]=decode_block(e.codec,c.take(std::size_t(e.stored)),std::size_t(e.length));views[i]=columns[i];
    }
    check(c.done(),"trailing cross-field bytes");return restore(rows,views,n,int(mode),extended);
}
}
std::string decode_trained(V data,std::size_t expected,const ModelBank& models) {
    check(expected>0 && expected<=max_block && !data.empty() && data.size()<=max_block,"invalid trained bounds");
    // Validate the entire bank even if no selected column uses rANS.
    for(const auto& row:models){unsigned sum=0;for(auto f:row){check(f>0 && f<=4096-sum,"invalid trained frequency");sum+=f;}check(sum==4096,"invalid trained frequency sum");}
    Cursor c{data};auto rows=c.var();check(rows>0 && rows<=expected/8,"invalid trained rows");
    struct Entry {unsigned codec;U n,stored;};
    std::array<Entry,5> entries{};U total=24;
    for(auto& e:entries){
        e.codec=c.byte();e.n=c.var();e.stored=e.codec?c.var():e.n;
        check((e.codec==0 || e.codec==1 || e.codec==27) && e.n>=rows && e.n<=max_block &&
              e.stored>0 && e.stored<=e.n && e.n<=max_block-total,"invalid trained entry");
        total+=e.n;
    }
    std::array<S,5> columns;std::array<V,5> views;
    for(unsigned i=0;i<5;++i){
        auto e=entries[i];auto payload=c.take(static_cast<std::size_t>(e.stored));
        if(e.codec==27){
            S stream("\0\1",2);unsigned sum=0;
            for(unsigned b=0;b<256;++b){
                auto f=models[i][b];check(f>0 && f<=4096-sum,"invalid trained frequency");sum+=f;
                stream.push_back(char(b));stream.push_back(char(f&255));stream.push_back(char(f>>8));
            }
            check(sum==4096,"invalid trained frequency sum");
            stream+=payload;columns[i]=rans(stream,static_cast<std::size_t>(e.n));
        }else columns[i]=decode_block(e.codec,payload,static_cast<std::size_t>(e.n));
        views[i]=columns[i];
    }
    check(c.done(),"trailing trained payload");return restore(rows,views,expected);
}
std::string decode_block(unsigned codec,V data,std::size_t expected) {
    detail::DecodedShape shape;
    return detail::decode_for_reader(codec,data,expected,shape);
}
std::string detail::decode_for_reader(unsigned codec,V data,std::size_t expected,detail::DecodedShape& shape) {
    // The marker is local to this decode. A compressed child or a stored
    // header cannot certify the shape of the outer records.
    shape={};
    check(expected>0 && expected<=max_block && !data.empty() && data.size()<=max_block,"invalid block bounds");
    switch(codec) {
        case 0: case 1: case 2: case 3: case 7: return standard(codec,data,expected);
        case 9: return rans(data,expected);
        case 12: return ghx::context(data,expected);
        case 13: return arithmetic(data,expected);
        case 16: return binary_columns(data,expected,shape);
        case 17: return binary_columns(data,expected,shape,2);
        case 18: return binary_columns(data,expected,shape,3);
        case 19: return cross_columns(data,expected);
        case 20: return binary_columns(data,expected,shape,3,true);
        case 21: {
            Cursor c{data};auto mode=c.byte();
            if(mode==0)return raw_lzma(c.take(data.size()-c.pos),expected);
            check(mode==1,"invalid raw LZMA2 mode");
            auto size=c.little(4);check(size>=24 && size<=max_block,"invalid filtered LZMA2 size");
            return restore_filtered(raw_lzma(c.take(data.size()-c.pos),std::size_t(size)),expected,shape);
        }
        case 22: return binary_columns(data,expected,shape,3,true,true);
        case 23: return binary_columns(data,expected,shape,3,true,true,true);
        case 24: return binary_columns(data,expected,shape,3,true,true,true,true);
        case 25: return cross_columns(data,expected,true);
        case 26: return binary_columns(data,expected,shape,3,true,true,true,true,true);
        case 30: return predictor_columns(data,expected);
        case 35: return record_dictionary(data,expected);
        case 40: return research::decode_binary_entropy(data,expected);
        case 11: case 15: return mixed(data,expected,codec==15);
        case 4: case 5: case 6: case 8: case 10: case 14: {
            Cursor c{data}; auto size=c.little(4);
            check(size>=24 && size<=max_block,"invalid filtered size");
            unsigned base=codec<=6?codec-3:codec-1;
            return restore_filtered(decode_block(base,c.take(data.size()-c.pos),std::size_t(size)),expected,shape);
        }
        default: throw std::runtime_error("unknown codec");
    }
}
}
