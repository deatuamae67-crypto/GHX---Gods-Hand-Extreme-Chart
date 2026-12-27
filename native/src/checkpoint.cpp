#include "ghx/checkpoint.hpp"
#include "ghx/stage_index.hpp"
#include "ghx/writer.hpp"
#include <rapidjson/writer.h>
#include <rapidjson/stringbuffer.h>
#include <sstream>
#include <random>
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
        {"auto",CompressionProfile::automatic},{"rapid",CompressionProfile::rapid},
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
void init_prefix_workspace(const fs::path& source,const fs::path& stage,const fs::path& index,
                           const fs::path& work,const fs::path& executable,const PrefixInitOptions& options){
    for(const auto& input:{source,stage,index,executable})outside(work,input);
    check(options.block_size && options.block_size<=max_block && options.page_rows>=1 && options.page_rows<=4096 &&
          options.section_rows<=4096 && (options.group_width==0 || options.group_width==16 || options.group_width==64 || options.group_width==256),
          "invalid native checkpoint initialization options");
    rapidjson::Document doc(rapidjson::kObjectType);auto& a=doc.GetAllocator();V config(rapidjson::kObjectType);
    auto string=[&](const char* name,const S& value){V key(name,a),v(value.data(),static_cast<rapidjson::SizeType>(value.size()),a);config.AddMember(key,v,a);};
    auto integer=[&](const char* name,U value){V key(name,a),v;v.SetUint64(value);config.AddMember(key,v,a);};
    auto flag=[&](const char* name,bool value){V key(name,a),v(value);config.AddMember(key,v,a);};
    auto source_hash=fingerprint(source),stage_hash=fingerprint(stage),index_hash=fingerprint(index),encoder_hash=fingerprint(executable);
    string("profile",options.profile);(void)profile(config["profile"]);
    string("source_sha256",source_hash);string("stage_sha256",stage_hash);string("index_sha256",index_hash);string("encoder_sha256",encoder_hash);
    string("encoder","native-prefix-v1");string("partition","gxsi-chunks");integer("schema",1);integer("prefix_schema",options.persist_pages?2:1);
    integer("block_size",options.block_size);integer("page_rows",options.page_rows);integer("group_width",options.group_width);integer("max_notes",options.max_notes);
    bool compact=options.compact || options.group_width || options.section_rows;
    flag("indexed",options.indexed);flag("compact",compact);flag("adaptive",options.adaptive);
    if(options.section_rows)integer("section_rows",options.section_rows);else config.AddMember("section_rows",V(rapidjson::kNullType),a);
    StageIndex input(stage,index);input.verify(source,options.max_notes);
    check(fingerprint(source)==source_hash && fingerprint(stage)==stage_hash && fingerprint(index)==index_hash &&
          fingerprint(executable)==encoder_hash,"checkpoint input changed during initialization");
    check(fs::symlink_status(work).type()==fs::file_type::not_found && fs::create_directory(work),"workspace must be a new directory");
    Lock lock(work);
    S header="GHX1";le32(header,options.group_width?8:options.section_rows?6:compact?4:3);
    auto create=[&](const char* name,std::string_view data){
        auto path=work/name;std::ofstream f(path,std::ios::binary);
        check(bool(f),"cannot initialize checkpoint file");
        f.write(data.data(),static_cast<std::streamsize>(data.size()));f.close();check(bool(f),"checkpoint initialization write failed");
        Stream stream(path,true);stream.sync();Digest hash;hash.update(data.data(),data.size());auto text=hash.finish();
        V desc(rapidjson::kArrayType),length,digest;length.SetUint64(data.size());digest.SetString(text.data(),static_cast<rapidjson::SizeType>(text.size()),a);
        desc.PushBack(length,a);desc.PushBack(digest,a);return desc;
    };
    auto prefix=create("prefix.bin",header),rows=create("rows.bin",std::string_view(""));
    doc.AddMember("config",config,a);doc.AddMember("chunk",0,a);doc.AddMember("notes",0,a);doc.AddMember("blocks",0,a);
    doc.AddMember("prefix",prefix,a);doc.AddMember("rows",rows,a);
    if(options.persist_pages){
        V pages(rapidjson::kObjectType),data(rapidjson::kObjectType);
        pages.AddMember("sections",0,a);pages.AddMember("block_pending",0,a);pages.AddMember("section_pending",0,a);
        for(auto name:page_names){V key(name,a);auto desc=create((S(name)+".bin").c_str(),"");data.AddMember(key,desc,a);}
        pages.AddMember("files",data,a);doc.AddMember("pages",pages,a);
    }
    publish_state(work,doc);
}
PrefixFinal finalize_prefix_workspace(const fs::path& source,const fs::path& stage,const fs::path& index,
                                    const fs::path& work,const fs::path& destination,const fs::path& executable){
    for(const auto& input:{source,stage,index,executable,destination})outside(work,input);
    check(fs::symlink_status(destination).type()==fs::file_type::not_found,"destination already exists");
    Lock lock(work);State state(work/"state.json");

    const auto& config=member(state.json,"config");
    check(string_value(member(config,"encoder"))=="native-prefix-v1" &&
          string_value(member(config,"partition"))=="gxsi-chunks","native encoder workspace required");
    auto unchanged=[&](){
        check(fingerprint(source)==sha(member(config,"source_sha256")) && fingerprint(stage)==sha(member(config,"stage_sha256")) &&
              fingerprint(index)==sha(member(config,"index_sha256")) && fingerprint(executable)==sha(member(config,"encoder_sha256")),
              "checkpoint input or encoder fingerprint mismatch");
    };
    unchanged();WriterOptions opts;
    opts.page_rows=static_cast<std::size_t>(uint(member(config,"page_rows")));
    opts.directory_groups=static_cast<std::size_t>(uint(member(config,"group_width")));
    const auto& section=member(config,"section_rows");opts.section_rows=section.IsNull()?0:static_cast<std::size_t>(uint(section));
    opts.compact_blocks=boolean(member(config,"compact"));opts.indexed=boolean(member(config,"indexed"));
    opts.max_notes=uint(member(config,"max_notes"));
    StageIndex input(stage,index);input.verify(source,opts.max_notes);
    check(state.chunks==input.chunks() && state.notes==input.notes() && (state.schema==1 || state.sections==input.sections()),"checkpoint not complete");
    {auto streams=open_streams(work,state,false);(void)verify(streams,state);}
    // The source prefix and rows are not modified; only committed extents are copied.
    auto parent=destination.parent_path();if(parent.empty())parent=".";
    std::random_device rng;fs::path dir;
    for(unsigned i=0;i<32;++i){auto candidate=parent/(".ghx-final-"+std::to_string(rng())+"-"+std::to_string(rng()));
        if(fs::create_directory(candidate)){dir=candidate;break;}}
    check(!dir.empty(),"cannot create finalization directory");
    struct Cleanup{fs::path path;~Cleanup(){std::error_code ec;fs::remove_all(path,ec);}}cleanup{dir};
    auto candidate=dir/"chart.ghx";Digest expected,expected_sections;S skeleton;
    U seen=0,sections=0;
    {
        std::ifstream prefix(work/"prefix.bin",std::ios::binary),rows(work/"rows.bin",std::ios::binary);
        std::ofstream out(candidate,std::ios::binary);check(bool(prefix)&&bool(rows)&&bool(out),"cannot open finalization streams");
        Writer writer(out,opts);
        SavedPageFiles saved;U completed_sections=0;
        if(state.schema==2){
            saved={work,state.files.at("block_pages").length,state.files.at("block_entries").length,
                   state.files.at("section_pages").length,state.files.at("section_entries").length,state.block_pending,state.sections};
            if(opts.section_rows)completed_sections=state.sections/opts.section_rows*opts.section_rows;
        }
        writer.adopt_prefix(prefix,rows,state.files.at("prefix").length,state.files.at("rows").length,state.notes,state.blocks,state.schema==2?&saved:nullptr);
        skeleton=stage_skeleton(input,writer,opts.section_rows,[&](const NoteRecord& n){
            S header;le32(header,n.section);le32(header,n.json.size());expected.update(header.data(),header.size());expected.update(n.json.data(),n.json.size());++seen;
        },[&](std::uint32_t ordinal,std::string_view payload){
            check(ordinal==sections,"final section ordinal mismatch");
            if(opts.section_rows){
                char delimiter=sections%opts.section_rows?',':'[';expected_sections.update(&delimiter,1);
                expected_sections.update(payload.data(),payload.size());
                if((sections+1)%opts.section_rows==0 || sections+1==input.sections())expected_sections.update("]",1);
            }
            ++sections;
        },completed_sections);
        check(seen==state.notes && sections==input.sections() && writer.finish(skeleton)==state.notes,"final checkpoint count mismatch");
        out.close();check(bool(out),"final checkpoint write failed");
    }
    Digest actual,actual_sections;
    {
        Reader reader(candidate);
        check(reader.revision()==state.revision && reader.blocks()==state.blocks && reader.sections()==sections &&
              reader.indexed()==opts.indexed && reader.directory_page_rows()==opts.page_rows &&
              reader.section_page_rows()==opts.section_rows && reader.directory_group_width()==opts.directory_groups &&
              reader.chart_json()==skeleton,"final checkpoint metadata mismatch");
        check(reader.visit_all([&](const NoteRecord& n){
            S header;le32(header,n.section);le32(header,n.json.size());actual.update(header.data(),header.size());actual.update(n.json.data(),n.json.size());
        },opts.max_notes)==state.notes && actual.finish()==expected.finish(),"final ordered record digest mismatch");
        if(opts.section_rows){
            for(U i=0;i<reader.section_pages();++i){auto data=reader.section_page_json(i);actual_sections.update(data.data(),data.size());}
            check(actual_sections.finish()==expected_sections.finish(),"final section digest mismatch");
        }
    }
    {Stream file(candidate,true);file.sync();}
    unchanged();
    // Reverify original committed prefixes before publication, including
    // changes during copying. The private workspace lock remains held.
    {auto streams=open_streams(work,state,false);(void)verify(streams,state);}
    auto bytes=fs::file_size(candidate);fs::create_hard_link(candidate,destination);sync_directory(parent);
    return {state.notes,state.blocks,bytes,expected.finish()};
}
PrefixAdvance advance_prefix_workspace(const fs::path& source,const fs::path& stage,const fs::path& index,
                                      const fs::path& work,const fs::path& executable,unsigned workers,U stop_after){
    check(workers>=1 && workers<=4,"invalid worker count");
    for(const auto& input:{source,stage,index,executable})outside(work,input);
    Lock lock(work);State state(work/"state.json");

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
    opts.page_rows=static_cast<std::size_t>(uint(member(config,"page_rows")));
    const auto& section=member(config,"section_rows");opts.section_rows=section.IsNull()?0:static_cast<std::size_t>(uint(section));
    StageIndex input(stage,index);input.verify(source,opts.max_notes);
    check(state.chunks<=input.chunks() && state.notes==(state.chunks?input.chunk(state.chunks-1).end_note:0) &&
          (state.schema==1 || state.sections==(state.chunks?input.chunk(state.chunks-1).end_section:0)),
          "checkpoint ordinal differs from GXSI");
    // Open and authenticate all committed prefixes before truncating any tail.
    auto streams=open_streams(work,state,true);auto& prefix=*streams.at("prefix");auto& rows=*streams.at("rows");
    std::map<S,std::unique_ptr<Digest>> hashes;
    PrefixAdvance result;result.recovered_chunks=state.chunks;result.notes=state.notes;result.blocks=state.blocks;
    for(const auto& item:state.files){
        auto h=std::make_unique<Digest>();auto& stream=*streams.at(item.first);
        stream.verify(item.second,item.first=="prefix"?state.revision:0,h.get());
        add(result.initial_hash_bytes,item.second.length);add(result.discarded_bytes,stream.size-item.second.length);
        hashes.emplace(item.first,std::move(h));
    }
    for(const auto& item:state.files){auto& stream=*streams.at(item.first);stream.truncate(item.second.length);stream.seek_end();}
    auto append_stream=[&](const S& key,std::string_view bytes){
        streams.at(key)->append(bytes,*hashes.at(key));add(result.append_hash_bytes,bytes.size());
    };
    U block_pending=state.block_pending,section_pending=state.section_pending,sections=state.sections;
    std::vector<SavedPageRow> block_rows;std::vector<S> section_rows;
    std::size_t block_charge=0,section_charge=2;
    auto add_block=[&](std::string_view data){
        auto row=parse_saved_page_row(data,opts.indexed);std::size_t cost=96;
        if(opts.indexed)for(const auto& bound:row.bounds)cost+=bound.size();
        check(cost<=max_block-block_charge,"checkpoint block page exceeds budget");
        block_charge+=cost;block_rows.push_back(std::move(row));
    };
    auto add_section=[&](std::string_view data){
        check(data.size()+bool(!section_rows.empty())<=max_block-section_charge,"checkpoint section page exceeds budget");
        section_charge+=data.size()+bool(!section_rows.empty());section_rows.emplace_back(data);
    };
    auto restore=[&](const S& key,U start,U count,const auto& accept){
        auto length=state.files.at(key).length;check(start<=length && start<=U(std::numeric_limits<std::streamoff>::max()),"invalid pending row offset");
        std::ifstream in(work/(key+".bin"),std::ios::binary);in.seekg(static_cast<std::streamoff>(start));check(bool(in),"pending row seek failed");
        U pos=start;
        for(U i=0;i<count;++i){
            char header[4];check(length-pos>=4 && bool(in.read(header,4)),"truncated pending row");pos+=4;
            U n=0;for(unsigned j=0;j<4;++j)n|=U(static_cast<unsigned char>(header[j]))<<(8*j);
            check(n && n<=max_block && n<=length-pos,"invalid pending row extent");
            S data(static_cast<std::size_t>(n),'\0');check(bool(in.read(data.data(),static_cast<std::streamsize>(n))),"truncated pending row data");
            pos+=n;accept(data);
        }
        check(pos==length,"pending row coverage mismatch");
    };
    if(state.schema==2){
        restore("rows",block_pending,state.blocks%opts.page_rows,add_block);
        if(opts.section_rows)restore("section_log",section_pending,sections%opts.section_rows,add_section);
    }
    auto flush_block=[&](){
        if(block_rows.size()!=opts.page_rows)return;
        auto page=encode_saved_block_page(block_rows,opts.indexed,streams.at("block_pages")->size);
        append_stream("block_pages",page.stored);append_stream("block_entries",page.entry);
        block_rows.clear();block_charge=0;block_pending=rows.size;
    };
    auto flush_section=[&](){
        if(section_rows.size()!=opts.section_rows)return;
        auto page=encode_saved_section_page(section_rows,streams.at("section_pages")->size);
        append_stream("section_pages",page.stored);append_stream("section_entries",page.entry);
        section_rows.clear();section_charge=2;section_pending=streams.at("section_log")->size;
    };
    PrefixChunkEncoder encoder(opts);
    for(U i=state.chunks;i<input.chunks();++i){
        auto chunk=input.chunk(i);check(chunk.begin_note==result.notes,"checkpoint chunk note gap");
        S raw;
        auto scan=input.visit_chunk(i,[&](const NoteRecord& n){
            constexpr U cap=max_block+max_note+13;
            check(raw.size()<=cap && n.json.size()+8<=cap-raw.size(),"native checkpoint chunk exceeds input budget");
            le32(raw,n.section);le32(raw,n.json.size());raw.append(n.json);
        },[&](std::uint32_t ordinal,std::string_view payload){
            if(state.schema!=2)return;
            check(ordinal==sections,"checkpoint section ordinal mismatch");++sections;
            if(opts.section_rows){
                S log;le32(log,payload.size());log.append(payload);append_stream("section_log",log);
                add_section(payload);flush_section();
            }
        });
        check(scan.notes==chunk.end_note-chunk.begin_note,"native checkpoint chunk count mismatch");
        U relative=0,frames=0;
        if(scan.notes){
            std::istringstream in(std::move(raw),std::ios::in|std::ios::binary);std::ostringstream unused1,unused2;
            auto encoded=encoder.encode(in,unused1,unused2,scan.notes,[&](std::string_view row,std::string_view frame){
                auto comma=row.find(',');check(comma!=std::string_view::npos && row.substr(0,comma)=="["+std::to_string(relative),"invalid relative block offset");
                S relocated="["+std::to_string(prefix.size);relocated.append(row.substr(comma));
                S log;le32(log,relocated.size());log+=relocated;
                append_stream("prefix",frame);append_stream("rows",log);
                if(state.schema==2){add_block(relocated);flush_block();}
                add(relative,frame.size());add(frames,1);
            });
            check(encoded.notes==scan.notes && encoded.blocks==frames && encoded.bytes==relative,"native checkpoint encoder count mismatch");
        }
        add(result.blocks,frames);result.notes=chunk.end_note;
        check(result.blocks<=result.notes,"native checkpoint block count exceeds notes");
        for(auto& item:streams)item.second->sync();
        auto& doc=state.json;doc["chunk"].SetUint64(i+1);doc["notes"].SetUint64(result.notes);doc["blocks"].SetUint64(result.blocks);
        set_descriptor(doc["prefix"],prefix.size,hashes.at("prefix")->finish(),doc.GetAllocator());
        set_descriptor(doc["rows"],rows.size,hashes.at("rows")->finish(),doc.GetAllocator());
        if(state.schema==2){
            check(sections==chunk.end_section,"checkpoint section coverage mismatch");
            auto& pages=doc["pages"];pages["sections"].SetUint64(sections);
            pages["block_pending"].SetUint64(block_pending);pages["section_pending"].SetUint64(section_pending);
            for(auto name:page_names)set_descriptor(pages["files"][name],streams.at(name)->size,hashes.at(name)->finish(),doc.GetAllocator());
        }
        publish_state(work,doc);++result.new_chunks;
        if(stop_after && result.new_chunks>=stop_after)break;
    }
    unchanged();
    result.complete=result.recovered_chunks+result.new_chunks==input.chunks();
    return result;
}
}
