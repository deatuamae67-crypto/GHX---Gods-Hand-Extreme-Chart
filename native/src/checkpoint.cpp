#include "ghx/checkpoint.hpp"
#include "ghx/stage_index.hpp"
#include "ghx/writer.hpp"
#include <rapidjson/writer.h>
#include <rapidjson/stringbuffer.h>
#include <sstream>
#include <rapidjson/document.h>
#include <openssl/evp.h>
#include <algorithm>
#include <array>
#include <cstdio>
#include <fstream>
#include <limits>
#include <map>
#include <memory>
#include <set>
#include <stdexcept>
#include <string>
#include <vector>
#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <io.h>
#else
#include <unistd.h>
#include <fcntl.h>
#endif

namespace ghx {
namespace {
namespace fs=std::filesystem;
using U=std::uint64_t;
using S=std::string;
using V=rapidjson::Value;
void check(bool b,const char* msg){if(!b)throw std::runtime_error(msg);}
constexpr U state_limit=65536;
const std::array<const char*,5> page_names={"block_pages","block_entries","section_pages","section_entries","section_log"};
struct Lock {
    fs::path path;
    explicit Lock(const fs::path& work):path(work/"lock"){
        check(fs::symlink_status(work).type()==fs::file_type::directory,"workspace must be a regular directory");
        check(fs::create_directory(path),"checkpoint workspace locked");
    }
    ~Lock(){std::error_code ec;fs::remove(path,ec);}
};
void regular(const fs::path& path){
    check(fs::symlink_status(path).type()==fs::file_type::regular,"checkpoint file must be regular");
    check(fs::hard_link_count(path)==1,"checkpoint file must not have hard links");
}
void unique_members(const V& value,unsigned depth=0){
    check(depth<=64,"checkpoint state nesting limit");
    if(value.IsObject()){
        std::set<S> keys;
        for(auto it=value.MemberBegin();it!=value.MemberEnd();++it){
            check(keys.emplace(it->name.GetString(),it->name.GetStringLength()).second,"duplicate checkpoint member");
            unique_members(it->value,depth+1);
        }
    }else if(value.IsArray())for(const auto& item:value.GetArray())unique_members(item,depth+1);
}
const V& member(const V& object,const char* name){
    check(object.IsObject() && object.HasMember(name),"missing checkpoint field");
    return object[name];
}
U uint(const V& value){check(value.IsUint64(),"invalid checkpoint integer");return value.GetUint64();}
bool boolean(const V& value){check(value.IsBool(),"invalid checkpoint boolean");return value.GetBool();}
S sha(const V& value){
    check(value.IsString() && value.GetStringLength()==64,"invalid checkpoint digest");
    S result(value.GetString(),value.GetStringLength());
    check(std::all_of(result.begin(),result.end(),[](char c){return (c>='0'&&c<='9')||(c>='a'&&c<='f');}),"invalid checkpoint digest");
    return result;
}
struct Descriptor {U length;S digest;};
Descriptor descriptor(const V& value){
    check(value.IsArray() && value.Size()==2,"invalid checkpoint descriptor");
    return {uint(value[0]),sha(value[1])};
}
struct State {
    rapidjson::Document json;
    std::map<S,Descriptor> files;
    U chunks=0,notes=0,blocks=0,sections=0,schema=0,block_pending=0,section_pending=0;
    unsigned revision=0;
    explicit State(const fs::path& path){
        regular(path);auto size=fs::file_size(path);
        check(size>0 && size<=state_limit,"invalid checkpoint state size");
        S text(static_cast<std::size_t>(size),'\0');std::ifstream in(path,std::ios::binary);
        check(bool(in.read(text.data(),static_cast<std::streamsize>(size))) && in.peek()==std::char_traits<char>::eof(),"checkpoint state read failed");
        check(text.find('\0')==S::npos,"checkpoint state contains NUL");
        json.Parse<rapidjson::kParseValidateEncodingFlag>(text.data(),text.size());
        check(!json.HasParseError() && json.IsObject(),"invalid checkpoint JSON");
        unique_members(json);
        const auto& config=member(json,"config");
        schema=uint(member(config,"prefix_schema"));check(schema==1 || schema==2,"unsupported prefix workspace schema");
        chunks=uint(member(json,"chunk"));notes=uint(member(json,"notes"));blocks=uint(member(json,"blocks"));
        check(blocks<=notes && notes<=uint(member(config,"max_notes")),"invalid checkpoint counters");
        auto page_rows=uint(member(config,"page_rows"));
        check(page_rows>=1 && page_rows<=4096,"invalid checkpoint page rows");
        auto compact=boolean(member(config,"compact"));auto group=uint(member(config,"group_width"));
        const auto& section=member(config,"section_rows");U section_rows=section.IsNull()?0:uint(section);
        check((section.IsNull() || section_rows>=1) && section_rows<=4096 && (!section_rows || compact) &&
              (!group || (compact && (group==16 || group==64 || group==256))),"invalid checkpoint layout");
        revision=group?8:section_rows?6:compact?4:3;
        (void)sha(member(config,"source_sha256"));(void)sha(member(config,"stage_sha256"));(void)sha(member(config,"index_sha256"));
        files.emplace("prefix",descriptor(member(json,"prefix")));files.emplace("rows",descriptor(member(json,"rows")));
        check(files.at("prefix").length>=8 && (blocks || files.at("prefix").length==8) &&
              (blocks || files.at("rows").length==0),"invalid empty prefix state");
        if(schema==2){
            const auto& pages=member(json,"pages");sections=uint(member(pages,"sections"));
            block_pending=uint(member(pages,"block_pending"));section_pending=uint(member(pages,"section_pending"));
            check(sections<=0x100000000ULL && block_pending<=files.at("rows").length,"invalid checkpoint pending state");
            const auto& data=member(pages,"files");check(data.IsObject() && data.MemberCount()==page_names.size(),"invalid page file set");
            for(auto name:page_names)files.emplace(name,descriptor(member(data,name)));
            check(blocks/page_rows<=std::numeric_limits<U>::max()/56 &&
                  files.at("block_entries").length==blocks/page_rows*56 &&
                  section_pending<=files.at("section_log").length,"invalid checkpoint page extent");
            if(section_rows){
                check(files.at("section_entries").length==sections/section_rows*48,"invalid section page extent");
            }else{
                check(section_pending==0 && !files.at("section_pages").length && !files.at("section_entries").length &&
                      !files.at("section_log").length,"unexpected section checkpoint files");
            }
        }
    }
};
class Digest {
    std::unique_ptr<EVP_MD_CTX,decltype(&EVP_MD_CTX_free)> ctx_{EVP_MD_CTX_new(),EVP_MD_CTX_free};
public:
    Digest(){check(ctx_ && EVP_DigestInit_ex(ctx_.get(),EVP_sha256(),nullptr)==1,"checkpoint hash init failed");}
    void update(const char* data,std::size_t size){check(EVP_DigestUpdate(ctx_.get(),data,size)==1,"checkpoint hash update failed");}
    S finish()const{
        std::unique_ptr<EVP_MD_CTX,decltype(&EVP_MD_CTX_free)> copy(EVP_MD_CTX_new(),EVP_MD_CTX_free);
        check(copy && EVP_MD_CTX_copy_ex(copy.get(),ctx_.get())==1,"checkpoint hash snapshot failed");
        std::array<unsigned char,32> bytes{};unsigned n=0;
        check(EVP_DigestFinal_ex(copy.get(),bytes.data(),&n)==1 && n==32,"checkpoint hash final failed");
        S result;constexpr char hex[]="0123456789abcdef";
        for(auto b:bytes){result+=hex[b>>4];result+=hex[b&15];}return result;
    }
};
void add(U& total,U amount){check(amount<=std::numeric_limits<U>::max()-total,"checkpoint byte counter overflow");total+=amount;}
class Stream {
    std::unique_ptr<std::FILE,decltype(&std::fclose)> f_{nullptr,std::fclose};
public:
    fs::path path;U size=0;
    Stream(const fs::path& p,bool writable):path(p){
        regular(path);size=fs::file_size(path);
#ifdef _WIN32
        f_.reset(_wfopen(path.c_str(),writable?L"r+b":L"rb"));
#else
        f_.reset(std::fopen(path.c_str(),writable?"r+b":"rb"));
#endif
        check(bool(f_),"cannot open checkpoint stream");
    }
    void seek_start(){
#ifdef _WIN32
        check(_fseeki64(f_.get(),0,SEEK_SET)==0,"checkpoint seek failed");
#else
        check(::fseeko(f_.get(),0,SEEK_SET)==0,"checkpoint seek failed");
#endif
    }
    void verify(const Descriptor& d,unsigned revision=0,Digest* retained=nullptr){
        check(d.length<=size,"committed extent exceeds file");
        seek_start();Digest local;auto& digest=retained?*retained:local;
        std::array<char,65536> buf{};U left=d.length;
        if(revision){
            check(left>=8 && std::fread(buf.data(),1,8,f_.get())==8 &&
                  std::string(buf.data(),4)=="GHX1" && static_cast<unsigned char>(buf[4])==revision &&
                  !buf[5] && !buf[6] && !buf[7],"invalid checkpoint archive header");
            digest.update(buf.data(),8);left-=8;
        }
        while(left){
            auto n=static_cast<std::size_t>(std::min<U>(left,buf.size()));
            check(std::fread(buf.data(),1,n,f_.get())==n,"truncated checkpoint prefix");
            digest.update(buf.data(),n);left-=n;
        }
        check(digest.finish()==d.digest,"committed checkpoint prefix hash mismatch");
    }
    void seek_end(){
#ifdef _WIN32
        check(_fseeki64(f_.get(),0,SEEK_END)==0,"checkpoint append seek failed");
#else
        check(::fseeko(f_.get(),0,SEEK_END)==0,"checkpoint append seek failed");
#endif
    }
    void append(std::string_view bytes,Digest& digest){
        check(bytes.size()<=std::numeric_limits<U>::max()-size,"checkpoint append overflow");
        check(std::fwrite(bytes.data(),1,bytes.size(),f_.get())==bytes.size(),"checkpoint append failed");
        digest.update(bytes.data(),bytes.size());size+=bytes.size();
    }
    void sync(){
        check(std::fflush(f_.get())==0,"checkpoint stream flush failed");
#ifdef _WIN32
        check(_commit(_fileno(f_.get()))==0,"checkpoint stream sync failed");
#else
        check(::fsync(fileno(f_.get()))==0,"checkpoint stream sync failed");
#endif
    }
    void truncate(U length){
        if(size==length)return;
        check(length<size,"checkpoint truncate would extend file");
        seek_start();
#ifdef _WIN32
        check(length<=static_cast<U>(std::numeric_limits<__int64>::max()) &&
              _chsize_s(_fileno(f_.get()),static_cast<__int64>(length))==0,"checkpoint truncate failed");
#else
        check(length<=static_cast<U>(std::numeric_limits<off_t>::max()) &&
              ::ftruncate(fileno(f_.get()),static_cast<off_t>(length))==0,"checkpoint truncate failed");
#endif
        size=length;sync();
    }
};
using Streams=std::map<S,std::unique_ptr<Stream>>;
Streams open_streams(const fs::path& work,const State& state,bool writable){
    Streams streams;
    for(const auto& item:state.files)streams.emplace(item.first,std::make_unique<Stream>(work/(item.first+".bin"),writable));
    return streams;
}
PrefixRecovery verify(Streams& streams,const State& state){
    PrefixRecovery result{state.chunks,state.notes,state.blocks,0,0,0};
    for(const auto& item:state.files){
        auto& stream=*streams.at(item.first);
        stream.verify(item.second,item.first=="prefix"?state.revision:0);
        add(result.verified_bytes,item.second.length);
        add(result.discarded_bytes,stream.size-item.second.length);++result.files;
    }
    return result;
}
void sync_directory(const fs::path& path){
#ifndef _WIN32
    int fd=::open(path.c_str(),O_RDONLY);
    check(fd>=0,"cannot open checkpoint directory");
    int status=::fsync(fd);::close(fd);check(status==0,"checkpoint directory sync failed");
#else
    (void)path;
#endif
}
void replace_state(const fs::path& next,const fs::path& current){
#ifdef _WIN32
    check(MoveFileExW(next.c_str(),current.c_str(),MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)!=0,"checkpoint state replacement failed");
#else
    fs::rename(next,current);
#endif
}
S fingerprint(const fs::path& path){
    std::ifstream f(path,std::ios::binary);check(bool(f),"cannot open checkpoint input");
    Digest hash;std::array<char,65536> data{};
    for(;;){
        f.read(data.data(),static_cast<std::streamsize>(data.size()));auto n=f.gcount();
        if(n)hash.update(data.data(),static_cast<std::size_t>(n));
        if(f.eof()){check(!f.bad(),"checkpoint input read failed");break;}
        check(bool(f),"checkpoint input read failed");
    }
    return hash.finish();
}
S string_value(const V& v){check(v.IsString(),"expected checkpoint string");return S(v.GetString(),v.GetStringLength());}
CompressionProfile profile(const V& v){
    const std::map<S,CompressionProfile> profiles={
        {"fast",CompressionProfile::fast},{"balanced",CompressionProfile::balanced},{"max",CompressionProfile::maximum},
        {"absolute",CompressionProfile::absolute},{"v11-absolute",CompressionProfile::v11_absolute},
        {"v12-absolute",CompressionProfile::v12_absolute},{"v13-absolute",CompressionProfile::v13_absolute},
        {"v14-absolute",CompressionProfile::v14_absolute},{"v20-absolute",CompressionProfile::v20_absolute},
        {"v21-absolute",CompressionProfile::v21_absolute},{"v22-absolute",CompressionProfile::v22_absolute},
        {"v23-absolute",CompressionProfile::v23_absolute},{"v25-absolute",CompressionProfile::v25_absolute},
        {"v26-absolute",CompressionProfile::v26_absolute},{"v38-absolute",CompressionProfile::v38_absolute}};
    auto it=profiles.find(string_value(v));check(it!=profiles.end(),"unsupported native checkpoint profile");return it->second;
}
void le32(S& out,U n){
    check(n<=0xffffffffULL,"checkpoint integer exceeds u32");
    for(unsigned i=0;i<4;++i)out.push_back(char((n>>(8*i))&255));
}
void set_descriptor(V& value,U length,const S& hash,rapidjson::Document::AllocatorType& alloc){
    value[0].SetUint64(length);value[1].SetString(hash.data(),static_cast<rapidjson::SizeType>(hash.size()),alloc);
}
void publish_state(const fs::path& work,rapidjson::Document& json){
    rapidjson::StringBuffer buffer;rapidjson::Writer<rapidjson::StringBuffer> writer(buffer);
    check(json.Accept(writer) && buffer.GetSize()<=state_limit,"checkpoint state serialization failed");
    auto next=work/"state.native-next.json";
    check(fs::symlink_status(next).type()==fs::file_type::not_found,"stale native candidate state");
    struct Cleanup {fs::path p;~Cleanup(){std::error_code ec;fs::remove(p,ec);}} cleanup{next};
    {std::ofstream f(next,std::ios::binary);check(bool(f),"cannot write candidate checkpoint state");
     f.write(buffer.GetString(),static_cast<std::streamsize>(buffer.GetSize()));f.close();check(bool(f),"candidate state write failed");}
    {Stream file(next,true);file.sync();}
    replace_state(next,work/"state.json");sync_directory(work);
}
void outside(const fs::path& work,const fs::path& input){
    auto w=fs::weakly_canonical(work);auto p=fs::weakly_canonical(input);
    while(true){
        check(p!=w,"checkpoint input inside workspace");
        if(p==p.parent_path())break;p=p.parent_path();
    }
}
}
PrefixRecovery recover_prefix_workspace(const fs::path& work,bool repair){
    Lock lock(work);State state(work/"state.json");
    auto streams=open_streams(work,state,repair);
    auto result=verify(streams,state); // all hashes checked before ANY truncation
    if(repair){
        for(const auto& item:state.files)streams.at(item.first)->truncate(item.second.length);
        sync_directory(work);
    }
    return result;
}
PrefixRecovery commit_prefix_workspace(const fs::path& work){
    Lock lock(work);auto current_path=work/"state.json",next_path=work/"state.next.json";
    State current(current_path),next(next_path);
    check(current.json["config"]==next.json["config"] && current.schema==next.schema &&
          next.chunks>current.chunks && next.notes>=current.notes && next.blocks>=current.blocks &&
          next.sections>=current.sections && next.block_pending>=current.block_pending &&
          next.section_pending>=current.section_pending,"checkpoint state is not a monotone continuation");
    auto streams=open_streams(work,current,true);
    (void)verify(streams,current);
    for(const auto& item:current.files){
        const auto& candidate=next.files.at(item.first);
        check(candidate.length>=item.second.length &&
              (candidate.length!=item.second.length || candidate.digest==item.second.digest),"checkpoint commit shrinks or rewrites a prefix");
    }
    auto result=verify(streams,next);
    check(result.discarded_bytes==0,"candidate state must describe exact stream extents");
    for(auto& item:streams)item.second->sync();
    {Stream candidate(next_path,true);candidate.sync();}
    replace_state(next_path,current_path);sync_directory(work);
    return result;
}
PrefixAdvance advance_prefix_workspace(const fs::path& source,const fs::path& stage,const fs::path& index,
                                      const fs::path& work,const fs::path& executable,unsigned workers,U stop_after){
    check(workers>=1 && workers<=4,"invalid worker count");
    for(const auto& input:{source,stage,index,executable})outside(work,input);
    Lock lock(work);State state(work/"state.json");
    check(state.schema==1,"native incremental advance requires schema 1 (no persisted pages)");
    const auto& config=member(state.json,"config");
    check(string_value(member(config,"encoder"))=="native-prefix-v1" &&
          string_value(member(config,"partition"))=="gxsi-chunks","native encoder workspace required");
    auto unchanged=[&](){
        check(fingerprint(source)==sha(member(config,"source_sha256")) &&
              fingerprint(stage)==sha(member(config,"stage_sha256")) &&
              fingerprint(index)==sha(member(config,"index_sha256")) &&
              fingerprint(executable)==sha(member(config,"encoder_sha256")),"checkpoint input or encoder fingerprint mismatch");
    };
    unchanged();
    WriterOptions opts;opts.profile=profile(member(config,"profile"));
    auto block=uint(member(config,"block_size"));check(block && block<=max_block,"invalid block target");
    opts.block_size=static_cast<std::size_t>(block);opts.indexed=boolean(member(config,"indexed"));
    opts.compact_blocks=boolean(member(config,"compact"));opts.adaptive_blocks=boolean(member(config,"adaptive"));
    opts.max_notes=uint(member(config,"max_notes"));opts.workers=workers;
    StageIndex input(stage,index);input.verify(source,opts.max_notes);
    check(state.chunks<=input.chunks() && state.notes==(state.chunks?input.chunk(state.chunks-1).end_note:0),
          "checkpoint ordinal differs from GXSI");
    // Open and authenticate all committed prefixes before truncating any tail.
    auto streams=open_streams(work,state,true);auto& prefix=*streams.at("prefix");auto& rows=*streams.at("rows");
    Digest ph,rh;prefix.verify(state.files.at("prefix"),state.revision,&ph);rows.verify(state.files.at("rows"),0,&rh);
    PrefixAdvance result;result.recovered_chunks=state.chunks;result.notes=state.notes;result.blocks=state.blocks;
    add(result.initial_hash_bytes,state.files.at("prefix").length);add(result.initial_hash_bytes,state.files.at("rows").length);
    add(result.discarded_bytes,prefix.size-state.files.at("prefix").length);
    add(result.discarded_bytes,rows.size-state.files.at("rows").length);
    prefix.truncate(state.files.at("prefix").length);rows.truncate(state.files.at("rows").length);
    prefix.seek_end();rows.seek_end();
    PrefixChunkEncoder encoder(opts);
    for(U i=state.chunks;i<input.chunks();++i){
        auto chunk=input.chunk(i);check(chunk.begin_note==result.notes,"checkpoint chunk note gap");
        S raw;
        auto scan=input.visit_chunk(i,[&](const NoteRecord& n){
            constexpr U cap=max_block+max_note+13;
            check(raw.size()<=cap && n.json.size()+8<=cap-raw.size(),"native checkpoint chunk exceeds input budget");
            le32(raw,n.section);le32(raw,n.json.size());raw.append(n.json);
        });
        check(scan.notes==chunk.end_note-chunk.begin_note,"native checkpoint chunk count mismatch");
        U relative=0,frames=0;
        if(scan.notes){
            std::istringstream in(std::move(raw),std::ios::in|std::ios::binary);std::ostringstream unused1,unused2;
            auto encoded=encoder.encode(in,unused1,unused2,scan.notes,[&](std::string_view row,std::string_view frame){
                auto comma=row.find(',');check(comma!=std::string_view::npos && row.substr(0,comma)=="["+std::to_string(relative),"invalid relative block offset");
                S relocated="["+std::to_string(prefix.size);relocated.append(row.substr(comma));
                S log;le32(log,relocated.size());log+=relocated;
                prefix.append(frame,ph);rows.append(log,rh);
                add(relative,frame.size());add(frames,1);
                add(result.append_hash_bytes,frame.size());add(result.append_hash_bytes,log.size());
            });
            check(encoded.notes==scan.notes && encoded.blocks==frames && encoded.bytes==relative,"native checkpoint encoder count mismatch");
        }
        add(result.blocks,frames);result.notes=chunk.end_note;
        check(result.blocks<=result.notes,"native checkpoint block count exceeds notes");
        prefix.sync();rows.sync();
        auto& doc=state.json;doc["chunk"].SetUint64(i+1);doc["notes"].SetUint64(result.notes);doc["blocks"].SetUint64(result.blocks);
        set_descriptor(doc["prefix"],prefix.size,ph.finish(),doc.GetAllocator());
        set_descriptor(doc["rows"],rows.size,rh.finish(),doc.GetAllocator());
        publish_state(work,doc);++result.new_chunks;
        if(stop_after && result.new_chunks>=stop_after)break;
    }
    unchanged();
    result.complete=result.recovered_chunks+result.new_chunks==input.chunks();
    return result;
}
}
