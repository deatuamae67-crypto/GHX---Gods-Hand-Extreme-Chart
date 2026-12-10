#include "ghx/stage_index.hpp"
#include "limits.hpp"
#include <rapidjson/document.h>
#include <openssl/evp.h>
#include <algorithm>
#include <array>
#include <fstream>
#include <limits>
#include <set>
#include <stdexcept>
#include <string>

namespace ghx {
namespace {
using U=std::uint64_t;
using S=std::string;
using V=std::string_view;
namespace fs=std::filesystem;
constexpr U header_size=196,entry_size=82,footer_size=44,stage_header=40,stage_footer=100;
void check(bool b,const char* msg){if(!b)throw std::runtime_error(msg);}
U get(V bytes,std::size_t offset,unsigned n){
    check(offset<=bytes.size() && n<=bytes.size()-offset,"short stage integer");
    U value=0;for(unsigned i=0;i<n;++i)value|=U(static_cast<unsigned char>(bytes[offset+i]))<<(8*i);
    return value;
}
void add(U& a,U b){check(b<=std::numeric_limits<U>::max()-a,"stage counter overflow");a+=b;}
class Hash {
    std::unique_ptr<EVP_MD_CTX,decltype(&EVP_MD_CTX_free)> ctx{EVP_MD_CTX_new(),EVP_MD_CTX_free};
public:
    Hash(){check(ctx && EVP_DigestInit_ex(ctx.get(),EVP_sha256(),nullptr)==1,"stage hash init failed");}
    void update(V data){check(EVP_DigestUpdate(ctx.get(),data.data(),data.size())==1,"stage hash update failed");}
    S finish(){
        std::array<unsigned char,32> bytes{};unsigned n=0;
        check(EVP_DigestFinal_ex(ctx.get(),bytes.data(),&n)==1 && n==32,"stage hash failed");
        return S(reinterpret_cast<const char*>(bytes.data()),bytes.size());
    }
};
S digest(V data){Hash h;h.update(data);return h.finish();}
class File {
public:
    std::ifstream in;U size;
    explicit File(const fs::path& p):in(p,std::ios::binary){
        check(bool(in),"cannot open stage or index");
        in.seekg(0,std::ios::end);auto end=in.tellg();check(end>=0,"cannot determine stage extent");size=static_cast<U>(end);
    }
    void seek(U offset){
        check(offset<=size && offset<=U(std::numeric_limits<std::streamoff>::max()),"stage seek outside extent");
        in.clear();in.seekg(static_cast<std::streamoff>(offset));check(bool(in),"stage seek failed");
    }
    S read(U n){
        check(n<=std::numeric_limits<std::streamsize>::max() && n<=S().max_size(),"stage allocation exceeds range");
        S result(static_cast<std::size_t>(n),'\0');
        check(bool(in.read(result.data(),static_cast<std::streamsize>(n))),"truncated stage or index");return result;
    }
    void hash_region(U start,U n,Hash& hash){
        check(start<=size && n<=size-start,"stage hash extent");seek(start);
        while(n){auto data=read(std::min<U>(n,1u<<20));hash.update(data);n-=data.size();}
    }
    S fingerprint(){Hash h;hash_region(0,size,h);return h.finish();}
};
S fingerprint(const fs::path& path){File file(path);return file.fingerprint();}
void json_shape(const rapidjson::Value& v,unsigned depth,U& nodes){
    check(depth<=128 && nodes<limits::manifest_nodes(),"stage JSON resource limit");++nodes;
    if(v.IsObject()){
        std::set<S> keys;
        for(auto it=v.MemberBegin();it!=v.MemberEnd();++it){
            check(keys.emplace(it->name.GetString(),it->name.GetStringLength()).second,"duplicate stage JSON member");
            json_shape(it->value,depth+1,nodes);
        }
    }else if(v.IsArray())for(const auto& item:v.GetArray())json_shape(item,depth+1,nodes);
}
rapidjson::Document json(V text){
    check(text.find('\0')==V::npos,"NUL in stage JSON");
    rapidjson::Document d;
    d.Parse<rapidjson::kParseValidateEncodingFlag|rapidjson::kParseIterativeFlag|rapidjson::kParseNumbersAsStringsFlag>(text.data(),text.size());
    check(!d.HasParseError(),"invalid stage JSON");U nodes=0;json_shape(d,0,nodes);return d;
}
void root_shape(V root){
    auto d=json(root);
    check(d.IsObject() && d.HasMember("song") && d["song"].IsObject() &&
          d["song"].HasMember("notes") && d["song"]["notes"].IsArray() &&
          d["song"]["notes"].Empty(),"invalid GXST root");
}
void section_shape(V payload,bool pending){
    auto d=json(payload);check(d.IsObject(),"invalid GXST section");
    check(!d.HasMember("sectionNotes") || (d["sectionNotes"].IsArray() && d["sectionNotes"].Empty()),"invalid GXST section skeleton");
    check(!pending || d.HasMember("sectionNotes"),"GXST notes lack sectionNotes");
}
struct Entry {StageChunk chunk;S hash;};
Entry decode(V data){
    check(data.size()==entry_size && get(data,48,1)<=1 && get(data,49,1)<=1,"invalid GXSI entry");
    return {{get(data,0,8),get(data,8,8),get(data,16,8),get(data,24,8),get(data,32,8),get(data,40,8),
             get(data,48,1)!=0,get(data,49,1)!=0},S(data.substr(50,32))};
}
}
struct StageIndex::Impl {
    File stage,index;
    fs::path stage_path,index_path;
    U end=0,total=0,section_count=0,count=0,target=0;
    S root,source_hash,stage_hash,events_hash,index_head,index_tail;
    Impl(const fs::path& s,const fs::path& i):stage(s),index(i),stage_path(s),index_path(i){
        check(stage.size>=stage_header+stage_footer+1 && index.size>=header_size+footer_size,"truncated GXST/GXSI");
        stage.seek(0);auto head=stage.read(stage_header);
        stage.seek(stage.size-stage_footer);auto tail=stage.read(stage_footer);
        check(V(head).substr(0,8)==V("GXST\x01\0\0\0",8) && V(tail).substr(0,4)=="GXSE","invalid GXST magic");
        source_hash=head.substr(8);end=get(tail,4,8);auto root_length=get(tail,12,8);
        total=get(tail,20,8);section_count=get(tail,28,8);events_hash=tail.substr(36,32);
        check(end>=stage_header && end<=stage.size-stage_footer && root_length &&
              root_length==stage.size-stage_footer-end && root_length<=limits::manifest_bytes() &&
              section_count<=0x100000000ULL,"invalid GXST extent");
        stage.seek(end);root=stage.read(root_length);check(digest(root)==tail.substr(68,32),"GXST root hash mismatch");root_shape(root);
        index.seek(0);index_head=index.read(header_size);
        check(V(index_head).substr(0,8)==V("GXSI\x01\0\0\0",8) && get(index_head,8,8)==stage.size &&
              V(index_head).substr(16,40)==head && V(index_head).substr(56,100)==tail,"GXSI binding mismatch");
        stage_hash=index_head.substr(156,32);target=get(index_head,188,8);
        check(target==65536 || target==1048576 || target==8388608,"invalid GXSI target");
        index.seek(index.size-footer_size);index_tail=index.read(footer_size);count=get(index_tail,4,8);
        U body=index.size-header_size-footer_size;
        check(V(index_tail).substr(0,4)=="GXIE" && body%entry_size==0 && count==body/entry_size,"invalid GXSI extent");
        index.seek(header_size);Hash h;h.update(index_head);U pos=stage_header,notes=0,sections=0;bool pending=false;
        for(U j=0;j<count;++j){
            auto raw=index.read(entry_size);h.update(raw);auto c=decode(raw).chunk;
            check(c.begin_byte==pos && c.end_byte>pos && c.end_byte<=end &&
                  c.begin_note==notes && c.end_note>=notes && c.end_note<=total &&
                  c.begin_section==sections && c.end_section>=sections && c.end_section<=section_count &&
                  c.pending_before==pending && (c.end_note>notes || c.end_section>sections) &&
                  (c.end_byte==end || c.end_byte-pos>=target),"invalid GXSI chain");
            pos=c.end_byte;notes=c.end_note;sections=c.end_section;pending=c.pending_after;
        }
        check(pos==end && notes==total && sections==section_count && !pending &&
              h.finish()==index_tail.substr(12),"GXSI count or hash mismatch");
    }
    Entry entry(U i){
        check(i<count,"GXSI chunk outside index");index.seek(header_size+i*entry_size);return decode(index.read(entry_size));
    }
    StageScan visit(U i,const NoteVisitor& note,const StageSectionVisitor& section,Hash* all=nullptr){
        auto e=entry(i);auto c=e.chunk;U extent=c.end_byte-c.begin_byte;
        S snapshot;bool small=extent<=max_block;Hash first;
        if(small){stage.seek(c.begin_byte);snapshot=stage.read(extent);first.update(snapshot);}
        else stage.hash_region(c.begin_byte,extent,first);
        check(first.finish()==e.hash,"GXSI chunk hash mismatch");
        if(!small)stage.seek(c.begin_byte);
        U pos=0,seen=c.begin_note,s=c.begin_section;bool pending=c.pending_before;Hash h;
        auto read_event=[&](U n){
            check(n<=extent-pos,"GXSI event crosses boundary");
            auto data=small?snapshot.substr(static_cast<std::size_t>(pos),static_cast<std::size_t>(n)):stage.read(n);
            pos+=n;h.update(data);if(all)all->update(data);return data;
        };
        while(pos<extent){
            // Exact Python chunk grammar: the first complete event at or
            // beyond the target ends the chunk (or final event extent).
            check(pos<target,"GXSI chunk exceeds canonical cut");
            auto head=read_event(13);auto kind=get(head,0,1),ordinal=get(head,1,4),n=get(head,5,8);
            check(kind<=1 && ordinal==s && n && n<=(kind==0?max_note:limits::manifest_bytes()),"invalid GXST indexed event");
            auto payload=read_event(n);
            if(kind==0){
                check(seen<c.end_note,"GXSI note count exceeded");
                validate_note_json(payload);
                if(note)note({static_cast<std::uint32_t>(ordinal),payload});
                ++seen;pending=true;
            }else{
                check(s<c.end_section,"GXSI section count exceeded");section_shape(payload,pending);
                if(section)section(static_cast<std::uint32_t>(ordinal),payload);
                ++s;pending=false;
            }
        }
        check(seen==c.end_note && s==c.end_section && pending==c.pending_after && h.finish()==e.hash,"GXSI chunk coverage or hash mismatch");
        U bytes=extent;if(!small)add(bytes,extent);
        return {seen-c.begin_note,s-c.begin_section,1,bytes};
    }
};
StageIndex::StageIndex(const fs::path& s,const fs::path& i):impl_(std::make_unique<Impl>(s,i)){}
StageIndex::~StageIndex()=default;
U StageIndex::notes()const{return impl_->total;}
U StageIndex::sections()const{return impl_->section_count;}
U StageIndex::chunks()const{return impl_->count;}
StageChunk StageIndex::chunk(U i){return impl_->entry(i).chunk;}
V StageIndex::root_json()const{return impl_->root;}
U StageIndex::locate(U ordinal){
    check(ordinal<notes(),"note ordinal outside GXST");U lo=0,hi=chunks();
    while(lo<hi){U mid=lo+(hi-lo)/2;if(chunk(mid).end_note<=ordinal)lo=mid+1;else hi=mid;}
    check(lo<chunks(),"missing GXSI note");auto c=chunk(lo);check(c.begin_note<=ordinal && ordinal<c.end_note,"GXSI note gap");return lo;
}
StageScan StageIndex::visit_chunk(U i,const NoteVisitor& n,const StageSectionVisitor& s){return impl_->visit(i,n,s);}
StageScan StageIndex::verify(const fs::path& source,U budget){
    auto& p=*impl_;check(notes()<=budget,"stage note budget exceeded");
    check(fingerprint(source)==p.source_hash && p.stage.fingerprint()==p.stage_hash,"GXST full fingerprint mismatch");
    auto index_hash=p.index.fingerprint();
    Hash events;StageScan result;
    for(U i=0;i<chunks();++i){
        auto r=p.visit(i,{},{},&events);
        add(result.notes,r.notes);add(result.sections,r.sections);add(result.chunks,r.chunks);add(result.event_bytes,r.event_bytes);
    }
    check(result.notes==notes() && result.sections==sections() && events.finish()==p.events_hash,"GXST event hash mismatch");
    check(fingerprint(source)==p.source_hash && fingerprint(p.stage_path)==p.stage_hash &&
          fingerprint(p.index_path)==index_hash,"stage source or index changed");
    return result;
}
StageScan StageIndex::records(U begin,U end,const NoteVisitor& visitor,U budget){
    check(begin<=end && end<=notes() && end-begin<=budget,"invalid stage note range or budget");
    StageScan result;if(begin==end)return result;
    for(U i=locate(begin);i<chunks();++i){
        auto c=chunk(i);if(c.begin_note>=end)break;U ordinal=c.begin_note;
        auto report=impl_->visit(i,[&](const NoteRecord& n){
            if(ordinal>=begin && ordinal<end){if(visitor)visitor(n);++result.notes;}++ordinal;
        },{});
        add(result.sections,report.sections);add(result.chunks,report.chunks);add(result.event_bytes,report.event_bytes);
        if(c.end_note>=end)break;
    }
    check(result.notes==end-begin,"stage range count mismatch");return result;
}
}
