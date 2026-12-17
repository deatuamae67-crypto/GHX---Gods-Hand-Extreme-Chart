#include "ghx/explicit_id_research.hpp"
#include "ghx/explicit_lookup.hpp"
#include "ghx/mapped_payload_research.hpp"
#include "ghx/codec.hpp"
#include <algorithm>
#include <array>
#include <cstdlib>
#include <cstring>
#include <limits>
#include <stdexcept>
#include <unordered_set>
#include <vector>
#include <zlib.h>
#include <bzlib.h>
#include <lzma.h>
#include <zstd.h>
#include <brotli/decode.h>
#include <openssl/evp.h>

namespace ghx::research {
namespace {
using V = std::string_view;
using U = std::uint64_t;
void need(bool ok, const char* message) { if (!ok) throw std::runtime_error(message); }
U le(V data) {
    need(data.size() <= 8, "integer extent");
    U v = 0;
    for (std::size_t i = 0; i < data.size(); ++i)
        v |= U(static_cast<unsigned char>(data[i])) << (8*i);
    return v;
}
struct Cursor {
    V data; std::size_t pos = 0;
    V take(std::size_t n) {
        need(n <= data.size()-pos, "short explicit extent");
        auto out = data.substr(pos,n); pos += n; return out;
    }
    U get(unsigned n) { return le(take(n)); }
};
unsigned bits(U v) { unsigned n=0; while(v){++n;v>>=1;} return n; }
U extract(V data, std::size_t i, unsigned width) {
    auto bit=i*width, byte=bit/8, shift=bit%8, n=(shift+width+7)/8;
    need(byte<=data.size() && n<=data.size()-byte,"packed extent");
    return (le(data.substr(byte,n))>>shift)&((U(1)<<width)-1);
}
void padding(V data, std::size_t n) {
    need(data.size()==(n+7)/8,"packed size");
    if(n%8)need((static_cast<unsigned char>(data.back())>>(n%8))==0,"packed padding");
}
// Limit Brotli's additional allocations, not just its output buffer.
struct Budget { std::size_t used=0; };
struct alignas(std::max_align_t) Allocation { std::size_t size; };
constexpr std::size_t brotli_budget=64u<<20;
void* allocate(void* opaque,std::size_t n) {
    auto& budget=*static_cast<Budget*>(opaque);
    if(n>brotli_budget-budget.used || sizeof(Allocation)>brotli_budget-budget.used-n)return nullptr;
    auto* a=static_cast<Allocation*>(std::malloc(sizeof(Allocation)+n));
    if(!a)return nullptr;
    a->size=n+sizeof(Allocation);budget.used+=a->size;return a+1;
}
void release(void* opaque,void* p) {
    if(!p)return;
    auto* a=static_cast<Allocation*>(p)-1;
    static_cast<Budget*>(opaque)->used-=a->size;std::free(a);
}
std::string single(unsigned mode,V data,std::size_t size) {
    need(size>0 && size<=max_block && !data.empty() && data.size()<=size,"byte codec budget");
    std::string out(size+1,'\0');
    if(mode==1 || mode==2){
        z_stream z{};need(inflateInit2(&z,mode==1?15:-15)==Z_OK,"DEFLATE init");
        z.next_in=reinterpret_cast<Bytef*>(const_cast<char*>(data.data()));z.avail_in=static_cast<uInt>(data.size());
        z.next_out=reinterpret_cast<Bytef*>(out.data());z.avail_out=static_cast<uInt>(out.size());
        auto result=inflate(&z,Z_FINISH);auto n=z.total_out;auto left=z.avail_in;inflateEnd(&z);
        need(result==Z_STREAM_END && n==size && left==0,"DEFLATE extent");
    }else if(mode==3){
        bz_stream z{};need(BZ2_bzDecompressInit(&z,0,0)==BZ_OK,"bzip2 init");
        z.next_in=const_cast<char*>(data.data());z.avail_in=static_cast<unsigned>(data.size());
        z.next_out=out.data();z.avail_out=static_cast<unsigned>(out.size());
        auto result=BZ2_bzDecompress(&z);auto n=out.size()-z.avail_out;auto left=z.avail_in;BZ2_bzDecompressEnd(&z);
        need(result==BZ_STREAM_END && n==size && left==0,"bzip2 extent");
    }else if(mode==4){
        lzma_options_lzma options{};options.dict_size=65536;
        lzma_filter filters[]={{LZMA_FILTER_LZMA2,&options},{LZMA_VLI_UNKNOWN,nullptr}};
        std::size_t in_pos=0,out_pos=0;
        auto result=lzma_raw_buffer_decode(filters,nullptr,reinterpret_cast<const uint8_t*>(data.data()),&in_pos,data.size(),reinterpret_cast<uint8_t*>(out.data()),&out_pos,out.size());
        need(result==LZMA_OK && in_pos==data.size() && out_pos==size,"LZMA2 extent");
    }else if(mode==5){
        need(data.size()>=4 && le(data.substr(0,4))==0xfd2fb528u,"Zstandard magic");
        need(ZSTD_getFrameContentSize(data.data(),data.size())==size && ZSTD_findFrameCompressedSize(data.data(),data.size())==data.size(),"Zstandard frame extent");
        auto n=ZSTD_decompress(out.data(),size,data.data(),data.size());
        need(!ZSTD_isError(n) && n==size,"Zstandard output extent");
    }else if(mode==6){
        Budget budget;
        std::unique_ptr<BrotliDecoderState,decltype(&BrotliDecoderDestroyInstance)> state(BrotliDecoderCreateInstance(allocate,release,&budget),BrotliDecoderDestroyInstance);
        need(bool(state),"Brotli init");
        auto* in=reinterpret_cast<const uint8_t*>(data.data());auto* dst=reinterpret_cast<uint8_t*>(out.data());
        auto available=data.size(),space=out.size();std::size_t total=0;
        auto result=BrotliDecoderDecompressStream(state.get(),&available,&in,&space,&dst,&total);
        need(result==BROTLI_DECODER_RESULT_SUCCESS && available==0 && total==size && out.size()-space==size,"Brotli extent");
    }else throw std::runtime_error("unknown byte codec");
    out.resize(size);return out;
}
std::string component(unsigned version,unsigned mode,V data,std::size_t size) {
    need(size>0 && size<=max_block && !data.empty() && data.size()<=size,"component extent");
    if(!mode){need(data.size()==size,"raw extent");return std::string(data);}
    unsigned limit=version==1?1:version==2?4:6;
    if(mode<=limit)return single(mode,data,size);
    unsigned inner=mode&15,outer=mode>>4;
    need(version>=2 && inner && outer && inner<=limit && outer<=limit && inner!=outer && data.size()>4,"layer mode");
    auto middle=le(data.substr(0,4));
    need(data.size()<middle && middle<size,"layer extent");
    return single(inner,single(outer,data.substr(4),std::size_t(middle)),size);
}
U dictionary_var(Cursor& c) {
    U n=0;
    for(unsigned j=0;j<5;++j){
        auto b=c.get(1);need(j<4 || b<=15,"dictionary integer overflow");
        n|=(b&127)<<(7*j);
        if(b<128){need(!j || b,"noncanonical dictionary integer");return n;}
    }
    throw std::runtime_error("dictionary integer overflow");
}
void append32(std::string& out,U n) {
    for(unsigned j=0;j<4;++j)out.push_back(char((n>>(8*j))&255));
}
std::string dictionary_component(unsigned version,unsigned mode,V data,std::size_t size,std::size_t k) {
    if(version<5 || !(mode&128))return component(version,mode,data,size);
    need(size<=max_block && k>=1 && k<=4096 && size>=9*k && data.size()>1 && data.size()<=size,"dictionary transform extent");
    Cursor c{data};auto variant=c.get(1);need(variant<=1,"dictionary transform");
    unsigned codec=mode&127;std::string expanded;V plain;
    if(codec){
        auto n=dictionary_var(c);auto body=c.take(data.size()-c.pos);
        need(n>0 && n<size && !body.empty() && body.size()<n,"transformed storage extent");
        expanded=component(version,codec,body,std::size_t(n));plain=expanded;
    }else plain=c.take(data.size()-c.pos);
    need(!plain.empty() && plain.size()<size,"transformed dictionary extent");
    Cursor d{plain};std::string out;out.reserve(size);std::size_t previous_start=0,previous_size=0;
    for(std::size_t j=0;j<k;++j){
        auto section=dictionary_var(d);auto shared=variant?dictionary_var(d):0;auto n=dictionary_var(d);
        need(shared<=previous_size && shared+n>0 && shared+n<=max_note,"dictionary note extent");
        need(8+shared+n<=size-out.size(),"dictionary raw budget");
        auto suffix=d.take(std::size_t(n));
        if(variant && shared<previous_size && !suffix.empty())
            need(out[previous_start+std::size_t(shared)]!=suffix[0],"noncanonical dictionary prefix");
        append32(out,4+shared+n);append32(out,section);
        // Numeric offsets remain valid even if the string reallocates.
        auto next_start=out.size();
        if(shared)out.append(out,previous_start,std::size_t(shared));
        out.append(suffix);
        previous_start=next_start;previous_size=std::size_t(shared+n);
    }
    need(d.pos==plain.size() && out.size()==size,"dictionary termination");
    return out;
}
}

std::string decode_explicit_bytes(unsigned mode, std::string_view data, std::size_t size) {
    return single(mode, data, size);
}

std::string decode_ghe6_id_page(std::string_view page, std::size_t bits) {
    need(page.size() >= 2 && bits > 0 && bits <= 65536u * 12u, "GHE6 page extent");
    auto raw = component(6, static_cast<unsigned char>(page.front()), page.substr(1), (bits + 7) / 8);
    padding(raw, bits);
    return raw;
}

struct ExplicitIdView::Impl {
    std::string owned, dictionary, cached;
    std::unique_ptr<MappedPayload> mapped;
    V wire, directory, data;
    std::vector<V> keys;
    std::size_t expected, rows=0, stride=0, pages=0, cached_page=std::numeric_limits<std::size_t>::max();
    unsigned version=0,width=0,offset_width=0;
    bool verified=false;
    Impl(std::string bytes,std::size_t n):owned(std::move(bytes)),wire(owned),expected(n){parse();}
    Impl(const std::filesystem::path& path,U offset,std::size_t length,std::size_t n):mapped(std::make_unique<MappedPayload>(path,offset,length)),wire(mapped->bytes()),expected(n){parse();}
    std::size_t offset(std::size_t p) const {
        need(p<=pages,"page offset ordinal");
        if(version<4)return std::size_t(le(directory.substr(4*p,4)));
        if(!p)return 0;
        if(p==pages)return data.size();
        return std::size_t(extract(directory,p-1,offset_width));
    }
    std::size_t count(std::size_t p) const {return std::min(stride,rows-p*stride);}
    void parse(){
        need(expected>0 && expected<=max_block && wire.size()>=4 && wire.size()<=max_block,"explicit frame extent");
        Cursor c{wire};auto magic=c.take(4);
        need(magic.substr(0,3)=="GHE" && magic[3]>='1' && magic[3]<='6',"explicit magic");
        version=unsigned(magic[3]-'0');
        unsigned dm;U k,dr,dn,sn;
        if(version==6){
            dm=unsigned(c.get(1));auto stride_id=c.get(1);
            need(stride_id<5,"compact header stride");stride=std::size_t(256)<<(2*stride_id);
            k=dictionary_var(c);need(k>=1 && k<=4096,"compact header alphabet");
            width=std::max(1u,bits(k-1));rows=std::size_t(dictionary_var(c));
            dr=dictionary_var(c);dn=dictionary_var(c);sn=dictionary_var(c);
        }else{
            width=unsigned(c.get(1));dm=unsigned(c.get(1));k=c.get(2);
            rows=std::size_t(c.get(4));stride=std::size_t(c.get(4));dr=c.get(4);dn=c.get(4);sn=c.get(4);
        }
        need(k>=1 && k<=4096 && width==std::max(1u,bits(k-1)),"explicit alphabet");
        need(stride==256 || stride==1024 || stride==4096 || stride==16384 || (version>=2 && stride==65536),"page stride");
        need(k<=rows && rows<=expected/9 && 9*k<=dr && dr<=expected && dn>0 && dn<=dr && sn>=2 && sn<=max_block,"explicit bounds");
        pages=(rows+stride-1)/stride;
        auto packed_dict=c.take(std::size_t(dn));
        offset_width=std::max(1u,bits(sn-1));
        auto dbits=(pages-1)*offset_width;
        directory=c.take(version>=4?(dbits+7)/8:4*(pages+1));data=c.take(std::size_t(sn));
        need(c.pos==wire.size(),"trailing explicit bytes");
        if(version>=4)padding(directory,dbits);
        need(offset(0)==0 && offset(pages)==sn,"directory sentinels");
        for(std::size_t p=0;p<pages;++p){auto a=offset(p),b=offset(p+1);need(a<b && b<=sn && b-a>=2 && b-a<=1+(count(p)*width+7)/8,"page extent");}
        dictionary=dictionary_component(version,dm,packed_dict,std::size_t(dr),std::size_t(k));
        // Normalize the owned dictionary once, in place. Its wire keys
        // are length, section, JSON. Ordered hashing uses section, JSON
        // byte count, JSON. The two headers have exactly the same size.
        Cursor d{dictionary};std::unordered_set<V> seen;
        keys.reserve(std::size_t(k));
        for(U j=0;j<k;++j){
            const auto start=d.pos;
            const auto n=d.get(4);need(n>4&&n<=max_note+4,"key extent");
            auto key=d.take(std::size_t(n));
            auto* p=dictionary.data()+start;
            std::memcpy(p,key.data(),4);
            for(unsigned i=0;i<4;++i)p[4+i]=char(((n-4)>>(8*i))&255);
            V record(p,std::size_t(n)+4);
            need(seen.insert(record).second,"duplicate key");
            keys.push_back(record);
        }
        need(d.pos==dictionary.size(),"trailing dictionary");
    }
    V page(std::size_t p){
        need(p<pages,"page ordinal");
        if(p!=cached_page){
            auto a=offset(p),b=offset(p+1);auto bytes=data.substr(a,b-a);auto n=count(p)*width;
            auto raw=component(version,static_cast<unsigned char>(bytes[0]),bytes.substr(1),(n+7)/8);
            padding(raw,n);cached=std::move(raw);cached_page=p;
        }
        return cached;
    }
    V key(V bytes,std::size_t i) const {
        auto id=extract(bytes,i,width);need(id<keys.size(),"ID range");return keys[std::size_t(id)];
    }
    void verify(V digest,const ExplicitIdView::Visitor& visitor,
                const BytesVisitor& stream={},const BytesVisitor& validate={},bool derive=false){
        verified=false;cached_page=std::numeric_limits<std::size_t>::max();
        need(derive || digest.size()==32,"digest extent");
        std::unique_ptr<EVP_MD_CTX,decltype(&EVP_MD_CTX_free)> md(EVP_MD_CTX_new(),EVP_MD_CTX_free);
        need(bool(md) && EVP_DigestInit_ex(md.get(),EVP_sha256(),nullptr)==1,"SHA init");
        // Every slot is consumed independently. Batch only the bytes
        // submitted to SHA-256, in the original occurrence order.
        std::string chunk;chunk.reserve(std::min<std::size_t>(expected,65536));
        auto commit=[&](V bytes){
            need(EVP_DigestUpdate(md.get(),bytes.data(),bytes.size())==1,"SHA update");
            if(stream)stream(bytes);
        };
        auto flush=[&](){if(!chunk.empty()){commit(chunk);chunk.clear();}};
        std::size_t distinct=0,size=0;
        const unsigned mask=(1u<<width)-1;
        for(std::size_t p=0;p<pages;++p){
            auto bytes=page(p);
            unsigned bits=0,available=0;
            std::size_t next=0;
            const auto rows_here=count(p);
            for(std::size_t i=0;i<rows_here;++i){
                // The refilled window contains at most 12 + 7 bits.
                while(available<width){
                    need(next<bytes.size(),"packed extent");
                    bits|=unsigned(static_cast<unsigned char>(bytes[next++]))<<available;
                    available+=8;
                }
                const auto id=bits&mask;
                bits>>=width;available-=width;
                need(id<keys.size(),"ID range");
                auto record=keys[id];
                auto note=record.substr(8);
                // First-use order means the known IDs are [0, distinct).
                if(id>=distinct){
                    need(id==distinct,"first-use order");
                    if(validate)validate(note);
                    ++distinct;
                }
                need(record.size()<=expected-size,"record budget");size+=record.size();
                if(record.size()>=65536){flush();commit(record);}
                else{
                    if(record.size()>65536-chunk.size())flush();
                    chunk.append(record);
                }
                if(visitor)visitor({std::uint32_t(le(record.substr(0,4))),note});
            }
            need(next==bytes.size()&&!bits,"packed padding");
        }
        flush();
        need(size==expected && distinct==keys.size(),"record extent");
        std::array<unsigned char,EVP_MAX_MD_SIZE> result{};unsigned len=0;
        need(EVP_DigestFinal_ex(md.get(),result.data(),&len)==1 && len==32,"SHA final");
        if (!derive) {
            need(V(reinterpret_cast<const char*>(result.data()),len)==digest,"record digest");
            verified=true;
        }
    }
};
ExplicitIdView::ExplicitIdView(std::string payload,std::size_t expected):impl_(std::make_unique<Impl>(std::move(payload),expected)){}
ExplicitIdView::ExplicitIdView(const std::filesystem::path& path,U offset,std::size_t length,std::size_t expected):impl_(std::make_unique<Impl>(path,offset,length,expected)){}
ExplicitIdView::~ExplicitIdView()=default;
void ExplicitIdView::verify(V digest,const Visitor& visitor){impl_->verify(digest,visitor);}
std::string ExplicitIdView::restore_records(const std::function<void(std::string_view)>& validate) {
    need(bool(validate), "missing note validator");
    std::string result;
    result.reserve(impl_->expected);
    impl_->verify({}, {}, [&](V bytes){ result.append(bytes); }, validate, true);
    return result;
}
void ExplicitIdView::verify_ordered(V digest,const Visitor& visitor,const BytesVisitor& stream,
                                    const BytesVisitor& validate){
    need(bool(visitor)&&bool(stream)&&bool(validate),"strict verification callbacks");
    impl_->verify(digest,visitor,stream,validate);
}
void ExplicitIdView::retain_verified_ids(ExplicitLookup& lookup){
    auto& v=*impl_;
    need(v.verified&&!v.mapped,"lookup needs fully verified owned frame");
    lookup.append(v.rows,v.width,v.dictionary,v.keys,v.pages,[&](std::size_t p){return v.page(p);});
}
void ExplicitIdView::accept_authenticated_frame(){
    need(!impl_->mapped,"authenticated frame must own immutable bytes");
    impl_->verified=true;
}
ExplicitIdView::Record ExplicitIdView::record_at(std::size_t ordinal){
    auto& v=*impl_;need(v.verified && ordinal<v.rows,"unverified or invalid ordinal");
    auto k=v.key(v.page(ordinal/v.stride),ordinal%v.stride);return {std::uint32_t(le(k.substr(0,4))),k.substr(8)};
}
std::size_t ExplicitIdView::rows() const noexcept{return impl_->rows;}
std::size_t ExplicitIdView::stride() const noexcept{return impl_->stride;}
unsigned ExplicitIdView::width() const noexcept{return impl_->width;}
}
