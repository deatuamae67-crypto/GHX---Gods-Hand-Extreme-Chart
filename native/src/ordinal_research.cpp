#include "ghx/ordinal_research.hpp"
#include "ghx/indexed_entropy_research.hpp"
#ifdef GHX_ENABLE_EXPLICIT_ORDINAL
#include "ghx/explicit_id_research.hpp"
#include "ghx/compact_global_ordinal.hpp"
#include "ghx/mapped_payload_research.hpp"
#endif
#include <algorithm>
#include <array>
#include <limits>
#include <stdexcept>
#include <utility>
#include <zlib.h>
#include <openssl/evp.h>

namespace ghx::research {
namespace {
using U=std::uint64_t;
using V=std::string_view;
using Pair=std::pair<U,U>;
constexpr U limit=std::numeric_limits<U>::max();
void need(bool x,const char* msg){if(!x)throw std::runtime_error(msg);}
U le(V s,std::size_t p,unsigned n){
    need(n<=8&&p<=s.size()&&n<=s.size()-p,"ordinal integer extent");
    U v=0;for(unsigned j=0;j<n;++j)v|=U(static_cast<unsigned char>(s[p+j]))<<(j*8);
    return v;
}
std::string read_at(std::ifstream& f,U pos,std::size_t n){
    need(pos<=U(std::numeric_limits<std::streamoff>::max())&&n<=std::size_t(std::numeric_limits<std::streamsize>::max()),"ordinal file offset");
    f.clear();f.seekg(static_cast<std::streamoff>(pos));
    std::string s(n,'\0');
    need(bool(f)&&bool(f.read(s.data(),static_cast<std::streamsize>(n))),"ordinal file read");return s;
}
struct Hash {
    std::unique_ptr<EVP_MD_CTX,decltype(&EVP_MD_CTX_free)> md{EVP_MD_CTX_new(),EVP_MD_CTX_free};
    Hash(){need(bool(md)&&EVP_DigestInit_ex(md.get(),EVP_sha256(),nullptr)==1,"ordinal hash init");}
    void add(V s){need(EVP_DigestUpdate(md.get(),s.data(),s.size())==1,"ordinal hash update");}
    void record(const NoteRecord& r){
        std::array<char,8> h{};
        for(unsigned j=0;j<4;++j){h[j]=char((r.section>>(j*8))&255);h[4+j]=char((r.json.size()>>(j*8))&255);}
        add(V(h.data(),h.size()));add(r.json);
    }
    std::string finish(){
        std::array<unsigned char,EVP_MAX_MD_SIZE> result{};unsigned n=0;
        need(EVP_DigestFinal_ex(md.get(),result.data(),&n)==1&&n==32,"ordinal hash final");
        return {reinterpret_cast<const char*>(result.data()),n};
    }
};
std::string file_hash(std::ifstream& f,U start,U n){
    Hash h;while(n){auto size=std::size_t(std::min<U>(n,1u<<20));h.add(read_at(f,start,size));start+=size;n-=size;}return h.finish();
}
std::string inflate_bounded(V data,std::size_t cap){
    std::string out(cap+1,'\0');
    z_stream z{};need(inflateInit(&z)==Z_OK,"locator inflate init");
    z.next_in=reinterpret_cast<Bytef*>(const_cast<char*>(data.data()));z.avail_in=static_cast<uInt>(data.size());
    z.next_out=reinterpret_cast<Bytef*>(out.data());z.avail_out=static_cast<uInt>(out.size());
    auto status=inflate(&z,Z_FINISH);auto n=z.total_out;auto left=z.avail_in;inflateEnd(&z);
    need(status==Z_STREAM_END&&left==0&&n<=cap,"locator inflate extent");
    out.resize(n);return out;
}
std::vector<Pair> page_decode(V wire,std::size_t count){
    need(count>=1&&count<=256&&wire.size()>1&&wire.size()<=1+count*16,"locator page extent");
    unsigned mode=static_cast<unsigned char>(wire[0]);V data=wire.substr(1);std::string owned;
    std::vector<Pair> rows;rows.reserve(count);
    if(mode==0||mode==1){
        if(mode==1){owned=inflate_bounded(data,count*16);data=owned;}
        need(data.size()==count*16,"locator raw extent");
        for(std::size_t j=0;j<count;++j)rows.emplace_back(le(data,j*16,8),le(data,j*16+8,8));
    }else if(mode==2||mode==3){
        if(mode==3){owned=inflate_bounded(data,count*20);data=owned;}
        std::size_t p=0;U a=0,b=0;
        auto var=[&](){U x=0;for(unsigned j=0;j<10;++j){
            need(p<data.size(),"short locator delta");unsigned v=static_cast<unsigned char>(data[p++]);
            need(j<9||v<=1,"locator delta overflow");x|=U(v&127)<<(7*j);
            if(v<128){need(!j||v,"noncanonical locator delta");return x;}
        }throw std::runtime_error("unterminated locator delta");};
        for(std::size_t j=0;j<count;++j){auto da=var(),db=var();need(da<=limit-a&&db<=limit-b,"locator overflow");a+=da;b+=db;rows.emplace_back(a,b);}
        need(p==data.size(),"trailing locator deltas");
    }else if(mode==4){
        need(data.size()==32,"affine locator extent");
        U a=le(data,0,8),b=le(data,8,8),da=le(data,16,8),db=le(data,24,8);
        need(count!=1||(!da&&!db),"singleton affine locator");
        if(count>1)need(da<=(limit-a)/(count-1)&&db<=(limit-b)/(count-1),"affine locator overflow");
        for(std::size_t j=0;j<count;++j)rows.emplace_back(a+j*da,b+j*db);
    }else throw std::runtime_error("unknown locator mode");
    for(std::size_t j=1;j<rows.size();++j)need(rows[j].first>=rows[j-1].first&&rows[j].second>=rows[j-1].second,"unordered locators");
    return rows;
}
U ceildiv(U x,U y){return x/y+U(x%y!=0);}
bool indexed_tag(unsigned c){return c>=43&&c<=53;}
bool explicit_tag(unsigned c){return c>=54&&c<=56;}
bool explicit_profile(unsigned version,unsigned c){return c==54||(version>=4&&c==55)||(version>=5&&c==56);}
#ifdef GHX_ENABLE_EXPLICIT_ORDINAL
const char* explicit_magic(unsigned c){return c==54?"GHE4":c==55?"GHE5":"GHE6";}
#endif
}
struct OrdinalReader::Impl {
    std::filesystem::path path;
    std::ifstream file;
    std::unique_ptr<Reader> reader;
    std::filesystem::file_time_type stamp;
    U size=0,prefix=0,index_size=0,total=0,stride=0,entries=0,pages=0,directory=0;
    unsigned version=0;
    QueryStats stats;
    ExplicitLookup lookup;
    U cached_page=limit;
    std::vector<Pair> page;
    std::size_t cached_block=std::numeric_limits<std::size_t>::max();
    std::unique_ptr<IndexedEntropyView> local;
#ifdef GHX_ENABLE_EXPLICIT_ORDINAL
    std::unique_ptr<ExplicitIdView> explicit_local;
    std::unique_ptr<CompactGlobalOrdinal> compact_index;
    U explicit_first=0;
    struct Proof {U first,count;std::array<unsigned char,32> digest;};
    std::vector<Proof> proofs;
    static std::array<unsigned char,32> identity(const Reader::BlockHeader& h,V payload){
        Hash hash;
        for(U field:{U(h.codec),h.count,h.payload_offset,U(h.raw_size),U(h.stored_size)}){
            std::array<char,8> raw{};
            for(unsigned i=0;i<8;++i)raw[i]=char((field>>(i*8))&255);
            hash.add(V(raw.data(),raw.size()));
        }
        hash.add(h.checksum);hash.add(payload);
        auto digest=hash.finish();std::array<unsigned char,32> result{};
        std::copy(digest.begin(),digest.end(),result.begin());return result;
    }
#endif
    Impl(const std::filesystem::path& p,U budget,[[maybe_unused]] U authentication_bytes,[[maybe_unused]] U lookup_bytes):path(p),file(p,std::ios::binary){
        need(bool(file)&&std::filesystem::is_regular_file(path),"cannot open ordinal archive");
        size=std::filesystem::file_size(path);stamp=std::filesystem::last_write_time(path);
        need(size>=60+105+24,"short ordinal archive");
        auto trailer=read_at(file,size-24,24);version=unsigned(le(trailer,4,4));prefix=le(trailer,8,8);index_size=le(trailer,16,8);
        bool supported=version==1||version==2;
#ifdef GHX_ENABLE_EXPLICIT_ORDINAL
        supported=supported||version==3||version==4||version==5||version==6;
#endif
        need(V(trailer).substr(0,4)=="GHXO"&&supported&&prefix>=60&&prefix<=size-24&&index_size==size-24-prefix&&index_size>=(version==6?105:136),"ordinal trailer");
        reader=std::make_unique<Reader>(path,false,prefix);
        need(reader->revision()>=3&&reader->revision()<=8,"ordinal archive revision");
        if(version>=2)need(reader->revision()==4&&!reader->indexed(),"research prefix layout");
        auto prefix_digest=file_hash(file,0,prefix);
        std::string head;
#ifdef GHX_ENABLE_EXPLICIT_ORDINAL
        if(version==6){
            compact_index=std::make_unique<CompactGlobalOrdinal>(file,prefix,index_size);
            stride=compact_index->stride();total=reader->declared_notes();
            need(total<=budget,"ordinal note budget");
            entries=ceildiv(total,stride);
            need(compact_index->entries()==entries,"ordinal index entry count");
        }else
#endif
        {
            head=read_at(file,prefix,96);
            need(V(head).substr(0,4)=="GHO2","ordinal index magic");
            stride=le(head,4,4);total=le(head,8,8);
            need((stride==256||stride==1024||stride==4096)&&total<=budget&&total==reader->declared_notes()&&le(head,16,8)==reader->blocks()&&le(head,24,8)==prefix,"ordinal source counters");
            entries=ceildiv(total,stride);pages=ceildiv(entries,256);
            need(pages<=(index_size-136)/8,"ordinal directory bounds");
            directory=index_size-32-(pages+1)*8;
            need(directory>=96&&offset(0)==96&&offset(pages)==directory,"ordinal directory endpoints");
            need(file_hash(file,prefix+96,index_size-128)==read_at(file,prefix+index_size-32,32),"ordinal index digest");
            need(prefix_digest==V(head).substr(32,32),"ordinal source digest");
        }
#ifdef GHX_ENABLE_EXPLICIT_ORDINAL
        if(version>=3)lookup.begin(lookup_bytes,total,reader->blocks());
        if(version>=3&&reader->blocks()&&reader->blocks()<=authentication_bytes/sizeof(Proof)){
            proofs.reserve(reader->blocks());
            if(proofs.capacity()>authentication_bytes/sizeof(Proof))std::vector<Proof>().swap(proofs);
            stats.table_bytes=proofs.capacity()*sizeof(Proof);
        }
#endif
        reader->validate_sections();
        U first=0,bucket=0,seen=0,previous=0;Hash records;
        auto visitor=[&](const NoteRecord& note){
            need(seen<total&&note.section<reader->sections()&&reader->section_has_notes(note.section)&&(!seen||note.section>=previous),"ordinal record order");
            if(version<3)records.record(note);
            previous=note.section;++seen;
        };
        for(std::size_t i=0;i<reader->blocks();++i){
            auto h=reader->block_header(i,budget-first);
            need(h.count<=total-first,"ordinal block count");
            U end=first+h.count;
            while(version!=6&&bucket<entries&&bucket*stride<end){
                need(bucket*stride>=first&&locator(bucket)==Pair(U(i),first),"ordinal locator/source mismatch");++bucket;
            }
            need(version>=3?explicit_profile(version,h.codec):!explicit_tag(h.codec),"explicit profile/block mismatch");
#ifdef GHX_ENABLE_EXPLICIT_ORDINAL
            if(version>=3){
                auto payload=read_at(file,h.payload_offset,h.stored_size);
                need(V(payload).substr(0,4)==explicit_magic(h.codec),"explicit profile magic");
                Proof proof{first,h.count,{}};
                if(stats.table_bytes)proof.digest=identity(h,payload);
                ExplicitIdView v(std::move(payload),h.raw_size);
                need(v.rows()==h.count,"explicit block count");
                v.verify_ordered(h.checksum,[&](const ExplicitIdView::Record& n){visitor({n.section,n.note});},
                                 [&](V bytes){records.add(bytes);},validate_note_json);
                if(lookup_bytes)v.retain_verified_ids(lookup);
                if(stats.table_bytes)proofs.push_back(proof);
            }else
#endif
            if(version==2&&indexed_tag(h.codec)){
                IndexedEntropyView v(h.codec,path,h.payload_offset,h.stored_size,h.raw_size);
                need(v.rows()==h.count,"indexed block count");
                v.verify(h.checksum,[&](const IndexedEntropyView::Record& n){validate_note_json(n.note);visitor({n.section,n.note});});
            }else{
                reader->visit_block(i,visitor,budget-first);
            }
            need(seen==end,"ordinal record count");first=end;
        }
        need(seen==total&&first==total,"ordinal record total");
        auto ordered_digest=records.finish();
#ifdef GHX_ENABLE_EXPLICIT_ORDINAL
        if(version==6){
            // Derive locators independently from authenticated physical block headers.
            // No locator from the new index may influence this expected sequence.
            U next_bucket=0,start=0,end=0;
            std::size_t next_block=0,current_block=0;
            compact_index->verify({total,U(reader->blocks()),prefix,prefix_digest,ordered_digest},
                [&](Pair& want){
                    if(next_bucket==entries)return false;
                    U ordinal=next_bucket*stride;
                    while(ordinal>=end){
                        need(next_block<reader->blocks(),"compact locator source overflow");
                        start=end;
                        auto h=reader->block_header(next_block,total-start);
                        need(h.count&&h.count<=total-start,"compact locator source count");
                        end=start+h.count;current_block=next_block++;
                    }
                    want={U(current_block),start};++next_bucket;return true;
                });
        }else
#endif
        {
            need(bucket==entries&&ordered_digest==V(head).substr(64,32),"ordinal ordered digest");
        }
        stable();lookup.finish();
#ifdef GHX_ENABLE_EXPLICIT_ORDINAL
        // A complete snapshot no longer needs cold frame proofs.
        if(lookup.ready()){std::vector<Proof>().swap(proofs);stats.table_bytes=0;}
#endif
    }
    void stable()const{need(std::filesystem::file_size(path)==size&&std::filesystem::last_write_time(path)==stamp,"ordinal input changed");}
    U offset(U i){need(i<=pages,"ordinal page index");return le(read_at(file,prefix+directory+i*8,8),0,8);}
    Pair locator(U bucket){
#ifdef GHX_ENABLE_EXPLICIT_ORDINAL
        if(compact_index)return compact_index->locator(bucket);
#endif
        need(bucket<entries,"ordinal bucket");U p=bucket/256;
        if(cached_page!=p){
            U a=offset(p),b=offset(p+1);auto n=std::size_t(std::min<U>(256,entries-p*256));
            need(a>=96&&a<b&&b<=directory&&b-a<=1+n*16,"ordinal page bounds");
            page=page_decode(read_at(file,prefix+a,std::size_t(b-a)),n);cached_page=p;
        }
        return page[std::size_t(bucket%256)];
    }
    Location locate(U i){
        need(i<total,"note ordinal");
        if(lookup.ready()){
            auto loc=lookup.locate(i);
            return {loc.block,loc.first,loc.count,1};
        }
        auto pair=locator(i/stride);
        U first=pair.second;need(pair.first<reader->blocks()&&first<=i/stride*stride,"invalid locator");
        auto block=std::size_t(pair.first);
        for(unsigned steps=1;steps<=stride;++steps){
            U count;
#ifdef GHX_ENABLE_EXPLICIT_ORDINAL
            if(!proofs.empty()){
                const auto& proof=proofs.at(block);
                need(proof.first==first,"ordinal locator differs from verified frame");
                count=proof.count;
            }else
#endif
            count=reader->block_header(block,total-first).count;
            if(steps==1)need(i/stride*stride-first<count,"ordinal bucket mismatch");
            if(i-first<count)return {block,first,count,steps};
            first+=count;need(++block<reader->blocks(),"locator overflow");
        }
        throw std::runtime_error("ordinal scan bound");
    }
    void visit(U i,const NoteVisitor& visitor){
        stable();need(i<total,"note ordinal");
#ifdef GHX_ENABLE_EXPLICIT_ORDINAL
        if(lookup.ready()){
            auto r=lookup.at(i);
            if(visitor)visitor({r.section,r.note});
            stable();return;
        }
        if(version>=3&&explicit_local&&i>=explicit_first&&i-explicit_first<explicit_local->rows()){
            auto r=explicit_local->record_at(std::size_t(i-explicit_first));
            if(visitor)visitor({r.section,r.note});
            stable();return;
        }
#endif
        auto loc=locate(i);auto h=reader->block_header(loc.block,loc.count);
#ifdef GHX_ENABLE_EXPLICIT_ORDINAL
        if(version>=3){
            auto payload=read_at(file,h.payload_offset,h.stored_size);
            need(h.count==loc.count&&explicit_profile(version,h.codec)&&
                 V(payload).substr(0,4)==explicit_magic(h.codec),"explicit block profile");
            if(!proofs.empty()){
                const auto& proof=proofs.at(loc.block);
                need(proof.first==loc.first&&proof.count==loc.count&&proof.digest==identity(h,payload),
                     "explicit frame changed after verification");
            }
            auto v=std::make_unique<ExplicitIdView>(std::move(payload),h.raw_size);
            need(v->rows()==loc.count,"explicit ordinal count");
            if(!proofs.empty()){v->accept_authenticated_frame();++stats.authenticated_loads;}
            else{v->verify(h.checksum);++stats.replayed_loads;}
            explicit_first=loc.first;explicit_local=std::move(v);
            auto r=explicit_local->record_at(std::size_t(i-explicit_first));
            if(visitor)visitor({r.section,r.note});
            stable();return;
        }
#endif
        if(version==2&&indexed_tag(h.codec)){
            if(!local||cached_block!=loc.block){
                auto v=std::make_unique<IndexedEntropyView>(h.codec,path,h.payload_offset,h.stored_size,h.raw_size);
                v->verify(h.checksum);need(v->rows()==loc.count,"local ordinal count");
                local=std::move(v);cached_block=loc.block;
            }
            auto r=local->record_at(std::size_t(i-loc.first));if(visitor)visitor({r.section,r.note});
        }else{
            U j=0;reader->visit_block(loc.block,[&](const NoteRecord& n){if(j++==i-loc.first&&visitor)visitor(n);},loc.count);
            need(j==loc.count,"fallback ordinal count");
        }
        stable();
    }
};
OrdinalReader::OrdinalReader(const std::filesystem::path& p,U b,U bytes,U lookup_bytes):
    impl_(std::make_unique<Impl>(p,b,bytes,lookup_bytes)){}
const ExplicitLookup* OrdinalReader::lookup()const noexcept{return impl_->lookup.ready()?&impl_->lookup:nullptr;}
OrdinalReader::QueryStats OrdinalReader::query_stats()const noexcept{return impl_->stats;}
OrdinalReader::~OrdinalReader()=default;
U OrdinalReader::notes()const{return impl_->total;}
OrdinalReader::Location OrdinalReader::locate(U i){impl_->stable();auto p=impl_->locate(i);impl_->stable();return p;}
void OrdinalReader::visit(U i,const NoteVisitor& v){impl_->visit(i,v);}
}
