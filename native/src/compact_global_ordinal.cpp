#include "ghx/compact_global_ordinal.hpp"
#include <algorithm>
#include <limits>
#include <memory>
#include <stdexcept>
#include <string_view>
#include <openssl/evp.h>
#include <zlib.h>

namespace ghx {
namespace {
using U = CompactGlobalOrdinal::U;
using Locator = CompactGlobalOrdinal::Locator;
constexpr U max_u = std::numeric_limits<U>::max();
constexpr U rows = 256, digest_size = 32;
void need(bool ok,const char* msg) { if(!ok) throw std::runtime_error(msg); }
U ceildiv(U a,U b) { return a/b + (a%b!=0); }
U add(U a,U b) { need(b<=max_u-a,"locator overflow"); return a+b; }
U mul(U a,U b) { need(!a || b<=max_u/a,"locator overflow"); return a*b; }
unsigned bits(U x) { unsigned n=0; while(x){++n;x>>=1;} return std::max(1u,n); }
template<class Read> U var(Read next) {
    U value=0;
    for(unsigned j=0;j<10;++j){
        unsigned b=next(); need(j<9 || b<=1,"locator varint overflow");
        value|=U(b&127)<<(7*j);
        if(b<128){need(!j || b,"noncanonical locator varint");return value;}
    }
    throw std::runtime_error("locator varint overflow");
}
struct Cursor {
    std::string_view data; std::size_t pos=0;
    unsigned byte(){need(pos<data.size(),"short locator page");return static_cast<unsigned char>(data[pos++]);}
    U fixed(){U v=0;for(unsigned i=0;i<8;++i)v|=U(byte())<<(8*i);return v;}
    U variable(){return var([this]{return byte();});}
    void end(){need(pos==data.size(),"trailing locator page data");}
};
std::string inflate(std::string_view data,std::size_t maximum) {
    std::string out(maximum+1,'\0'); z_stream z{};
    z.next_in=reinterpret_cast<Bytef*>(const_cast<char*>(data.data()));z.avail_in=static_cast<uInt>(data.size());
    z.next_out=reinterpret_cast<Bytef*>(out.data());z.avail_out=static_cast<uInt>(out.size());
    need(inflateInit(&z)==Z_OK,"locator inflate init");
    auto status=::inflate(&z,Z_FINISH);auto n=z.total_out;auto left=z.avail_in;
    inflateEnd(&z);need(status==Z_STREAM_END && n<=maximum && !left,"locator inflate extent");
    out.resize(n);return out;
}
std::vector<Locator> decode(std::string_view wire,U count) {
    need(count>=1 && count<=rows && wire.size()>1 && wire.size()<=1+count*16,"locator page bounds");
    unsigned mode=static_cast<unsigned char>(wire.front());wire.remove_prefix(1);
    std::string expanded;std::vector<Locator> result;result.reserve(static_cast<std::size_t>(count));
    if(mode==1 || mode==3){expanded=inflate(wire,static_cast<std::size_t>(count*(mode==1?16:20)));wire=expanded;}
    Cursor c{wire};
    if(mode<=1){
        need(wire.size()==count*16,"raw locator extent");
        for(U i=0;i<count;++i){auto a=c.fixed();auto b=c.fixed();result.emplace_back(a,b);}
    }else if(mode<=3){
        U a=0,b=0;for(U i=0;i<count;++i){a=add(a,c.variable());b=add(b,c.variable());result.emplace_back(a,b);}
    }else if(mode<=5){
        if(mode==4)need(wire.size()==32,"affine extent");
        auto value=[&]{return mode==4?c.fixed():c.variable();};
        auto a=value();auto b=value();auto da=value();auto db=value();
        need(count!=1 || (!da && !db),"singleton affine");
        add(a,mul(count-1,da));add(b,mul(count-1,db));
        for(U i=0;i<count;++i)result.emplace_back(a+i*da,b+i*db);
    }else throw std::runtime_error("locator mode");
    c.end();
    for(std::size_t i=1;i<result.size();++i)need(result[i].first>=result[i-1].first && result[i].second>=result[i-1].second,"unordered locators");
    return result;
}
}
std::string CompactGlobalOrdinal::read_at(U off,std::size_t n) {
    need(off<=size_ && n<=size_-off,"index read extent");
    std::string out(n,'\0');stream_.seekg(static_cast<std::streamoff>(start_+off));
    need(bool(stream_),"index seek");
    stream_.read(out.data(),static_cast<std::streamsize>(n));need(bool(stream_),"short index read");return out;
}
CompactGlobalOrdinal::CompactGlobalOrdinal(std::istream& stream,U start,U size):stream_(stream),start_(start),size_(size) {
    need(size>=105 && add(start,size)<=static_cast<U>(std::numeric_limits<std::streamoff>::max()),"index size");
    stream_.seekg(0,std::ios::end);auto end=stream_.tellg();need(end>=0 && start+size<=static_cast<U>(end),"index stream extent");
    need(read_at(0,4)=="GHO3","index magic");
    unsigned code=static_cast<unsigned char>(read_at(4,1)[0]);need(code<3,"stride code");stride_=U(256)<<(2*code);
    U pos=5;auto next=[&]{auto b=static_cast<unsigned char>(read_at(pos,1)[0]);++pos;return unsigned(b);};
    binding_.total=var(next);binding_.blocks=var(next);binding_.source_size=var(next);data_=var(next);
    binding_.source_hash=read_at(pos,32);pos+=32;binding_.record_hash=read_at(pos,32);pos+=32;header_=pos;
    need(binding_.source_size && binding_.blocks<=binding_.total && bool(binding_.blocks)==bool(binding_.total),"source counters");
    entries_=ceildiv(binding_.total,stride_);pages_=ceildiv(entries_,rows);
    width_=bits(data_?data_-1:0);auto dirbits=mul(pages_?pages_-1:0,width_);directory_=add(header_,data_);
    need(add(add(directory_,ceildiv(dirbits,8)),digest_size)==size_,"index extent");
    need(2*pages_<=data_ && data_<=add(pages_,mul(entries_,16)),"page data bounds");
    if(dirbits%8)need((static_cast<unsigned char>(read_at(size_-33,1)[0])>>(dirbits%8))==0,"directory padding");
}
CompactGlobalOrdinal::U CompactGlobalOrdinal::offset(U page) {
    need(page<=pages_,"page ordinal");if(!page)return 0;if(page==pages_)return data_;
    U bit=(page-1)*width_;unsigned shift=unsigned(bit%8);
    auto data=read_at(directory_+bit/8,(shift+width_+7)/8);U value=0;
    for(unsigned j=0;j<width_;++j){unsigned k=shift+j;value|=U((static_cast<unsigned char>(data[k/8])>>(k%8))&1) << j;}
    return value;
}
std::vector<CompactGlobalOrdinal::Locator> CompactGlobalOrdinal::read_page(U page){
    need(page<pages_,"page ordinal");auto a=offset(page);auto b=offset(page+1);auto n=std::min(rows,entries_-page*rows);
    need(a<b && b<=data_ && b-a<=1+n*16,"locator page extent");return decode(read_at(header_+a,static_cast<std::size_t>(b-a)),n);
}
void CompactGlobalOrdinal::verify(const Binding& b,const Next& expected) {
    verified_=false;cache_.clear();cached_page_=max_u;
    need(b.total==binding_.total && b.blocks==binding_.blocks && b.source_size==binding_.source_size && b.source_hash==binding_.source_hash && b.record_hash==binding_.record_hash,"source binding");
    std::unique_ptr<EVP_MD_CTX,decltype(&EVP_MD_CTX_free)> md(EVP_MD_CTX_new(),EVP_MD_CTX_free);
    need(bool(md) && EVP_DigestInit_ex(md.get(),EVP_sha256(),nullptr)==1,"index hash init");
    U pos=0;
    while(pos<size_-digest_size){auto data=read_at(pos,static_cast<std::size_t>(std::min<U>(1<<20,size_-digest_size-pos)));need(EVP_DigestUpdate(md.get(),data.data(),data.size())==1,"index hash update");pos+=data.size();}
    unsigned char hash[EVP_MAX_MD_SIZE];unsigned n=0;need(EVP_DigestFinal_ex(md.get(),hash,&n)==1 && n==32 && std::string(reinterpret_cast<char*>(hash),n)==read_at(pos,32),"index digest");
    U count=0;Locator want;
    for(U p=0;p<pages_;++p)for(auto actual:read_page(p)){
        need(expected(want) && actual==want,"locator/source mismatch");
        need(actual.first<b.blocks && actual.second<=count*stride_,"locator bounds");++count;
    }
    need(count==entries_ && !expected(want),"locator/source count");verified_=true;
}
CompactGlobalOrdinal::Locator CompactGlobalOrdinal::locator(U bucket){
    need(verified_ && bucket<entries_,"unverified index or locator ordinal");U p=bucket/rows;
    if(cached_page_!=p){cache_=read_page(p);cached_page_=p;}return cache_.at(static_cast<std::size_t>(bucket%rows));
}
}
