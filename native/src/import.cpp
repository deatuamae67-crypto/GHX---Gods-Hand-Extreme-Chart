#include "ghx/writer.hpp"
#include "ghx/stage_index.hpp"
#include "ghx/temporal.hpp"
#include "limits.hpp"
#include <rapidjson/document.h>
#include <algorithm>
#include <chrono>
#include <openssl/evp.h>
#include <array>
#include <fstream>
#include <functional>
#include <random>
#include <set>
#include <stdexcept>
#include <system_error>
#include <tuple>
#include <sstream>
#include <cstdio>
#include <limits>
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
using S=std::string;
using V=std::string_view;
using U=std::uint64_t;
void check(bool b,const char* msg) {if(!b) throw std::runtime_error(msg);}
void append(S& out,V value,std::size_t limit) {
    check(out.size()<=limit && value.size()<=limit-out.size(),"JSON value exceeds limit");out.append(value);
}
bool ws(int c) {return c==' ' || c=='\n' || c=='\r' || c=='\t';}
class RecordDigest {
    std::unique_ptr<EVP_MD_CTX,decltype(&EVP_MD_CTX_free)> ctx{EVP_MD_CTX_new(),EVP_MD_CTX_free};
public:
    RecordDigest(){check(ctx && EVP_DigestInit_ex(ctx.get(),EVP_sha256(),nullptr)==1,"record hash init failed");}
    void bytes(V value){check(EVP_DigestUpdate(ctx.get(),value.data(),value.size())==1,"metadata hash update failed");}
    void add(std::uint32_t section,V note){
        std::array<unsigned char,8> header{};
        for(unsigned i=0;i<4;++i){header[i]=static_cast<unsigned char>(section>>(8*i));
            header[4+i]=static_cast<unsigned char>(note.size()>>(8*i));}
        check(EVP_DigestUpdate(ctx.get(),header.data(),header.size())==1 &&
              EVP_DigestUpdate(ctx.get(),note.data(),note.size())==1,"record hash update failed");
    }
    std::array<unsigned char,32> snapshot()const{
        std::unique_ptr<EVP_MD_CTX,decltype(&EVP_MD_CTX_free)> copy(EVP_MD_CTX_new(),EVP_MD_CTX_free);
        check(copy && EVP_MD_CTX_copy_ex(copy.get(),ctx.get())==1,"record hash snapshot failed");
        std::array<unsigned char,32> result{};unsigned len=0;
        check(EVP_DigestFinal_ex(copy.get(),result.data(),&len)==1 && len==32,"record hash snapshot final failed");return result;
    }
    std::array<unsigned char,32> finish(){
        std::array<unsigned char,32> result{};unsigned len=0;
        check(EVP_DigestFinal_ex(ctx.get(),result.data(),&len)==1 && len==32,"record hash failed");return result;
    }
};
struct StageCursor {
    U sections=0,section_start=0,source_end=0,current_section_start=0;
    bool pending=false;
};
class Parser {
    std::istream& in;
    // Use the stream's own buffer. Checkpoints observe its exact position
    // through tellg/seekg, without a second layer of lookahead.
    std::streambuf* input=in.rdbuf();
    Writer* writer;
    NoteVisitor stage_note;
    StageSectionVisitor stage_section;
    StageCursor* stage_cursor=nullptr;
    RecordDigest& digest;
    RecordDigest& section_digest;
    const std::size_t section_rows;
    const std::size_t meta_limit=limits::manifest_bytes();
    int peek() {
        int c=input->sgetc();
        while(ws(c))c=input->snextc();
        return c;
    }
    void expect(char c) {check(peek()==c,"unexpected JSON token");input->sbumpc();}
    void ch(S& out,char c,std::size_t limit) {check(out.size()<limit,"JSON value exceeds limit");out.push_back(c);}
    S string(std::size_t limit) {
        expect('"');S out="\"";bool escape=false;
        while(true) {
            int c=input->sbumpc();check(c!=EOF && c>=32,"invalid JSON string");
            ch(out,char(c),limit);
            if(escape) escape=false;
            else if(c=='\\') escape=true;
            else if(c=='"') return out;
        }
    }
    S key_name(const S& raw) {
        rapidjson::Document d;d.Parse<rapidjson::kParseValidateEncodingFlag>(raw.data(),raw.size());
        check(!d.HasParseError() && d.IsString(),"invalid JSON key");
        return S(d.GetString(),d.GetStringLength());
    }
    template<class F> S object(F member,std::size_t limit) {
        expect('{');S out="{";std::set<S> keys;
        if(peek()=='}') {input->sbumpc();return "{}";}
        while(true) {
            auto raw=string(limit);auto name=key_name(raw);
            check(keys.insert(name).second,"duplicate JSON key");
            expect(':');append(out,raw,limit);ch(out,':',limit);
            append(out,member(name),limit);
            if(peek()=='}') {input->sbumpc();ch(out,'}',limit);return out;}
            expect(',');ch(out,',',limit);
        }
    }
    S value(std::size_t limit,unsigned depth=0) {
        check(depth<128,"JSON depth exceeds limit");
        int c=peek();
        if(c=='"') return string(limit);
        if(c=='{') return object([&](const S&){return value(limit,depth+1);},limit);
        if(c=='[') {
            input->sbumpc();S out="[";
            if(peek()==']') {input->sbumpc();return "[]";}
            while(true) {
                append(out,value(limit,depth+1),limit);
                if(peek()==']') {input->sbumpc();ch(out,']',limit);return out;}
                expect(',');ch(out,',',limit);
            }
        }
        S out;
        while((c=input->sgetc())!=EOF && !ws(c) && c!=',' && c!=']' && c!='}') {
            ch(out,char(input->sbumpc()),limit);
        }
        check(!out.empty(),"expected JSON value");
        return out; // full native JSON validation rejects invalid literals
    }
    U source_position(){
        auto pos=in.tellg();check(pos>=0,"cannot determine stage parser position");return static_cast<U>(pos);
    }
    void source_seek(U pos){
        check(pos<=U(std::numeric_limits<std::streamoff>::max()),"stage parser seek exceeds range");
        in.clear();in.seekg(static_cast<std::streamoff>(pos));check(bool(in),"stage parser seek failed");
    }
    // Reuse a single note buffer per section. Append each primitive as
    // one token, then require a real separator. Removing whitespace without
    // a token boundary check would turn an invalid "1 2" into "12".
    void note_array(S& note) {
        expect('[');
        note.clear();
        note.push_back('[');
        for(;;){
            auto c=peek();
            if(c=='"' || c=='{' || c=='[')append(note,value(max_note,1),max_note);
            else{
                auto start=note.size();
                while(c!=EOF && !ws(c) && c!=',' && c!=']' && c!='}'){
                    ch(note,char(input->sbumpc()),max_note);
                    c=input->sgetc();
                }
                check(note.size()!=start,"expected note field");
            }
            c=peek();
            check(c==']' || c==',',"invalid note separator");
            ch(note,char(input->sbumpc()),max_note);
            if(c==']')return;
        }
    }
    S notes(std::uint32_t section) {
        expect('[');
        if(stage_cursor && stage_cursor->pending && stage_cursor->sections==section){
            check(source_position()<=stage_cursor->source_end,"invalid saved note cursor");
            source_seek(stage_cursor->source_end);
            if(peek()==']'){input->sbumpc();return "[]";}
            expect(',');
        }
        if(peek()==']') {input->sbumpc();return "[]";}
        S note;note.reserve(32);
        while(true) {
            note_array(note);
            if(stage_note)stage_note({section,note});else writer->append(section,note);
            digest.add(section,note);
            if(peek()==']') {input->sbumpc();return "[]";}
            expect(',');
        }
    }
    S sections() {
        expect('[');S out="[";U section=0;
        if(stage_cursor && stage_cursor->source_end){
            section=stage_cursor->sections;
            auto at=stage_cursor->pending?stage_cursor->section_start:stage_cursor->source_end;
            check(source_position()<=at,"invalid saved section cursor");source_seek(at);
            if(!stage_cursor->pending){
                if(peek()==']'){input->sbumpc();return "[]";}
                expect(',');
            }
        }
        if(peek()==']') {input->sbumpc();return "[]";}
        while(true) {
            check(section<=0xffffffffu,"section index overflow");
            if(stage_cursor){(void)peek();stage_cursor->current_section_start=source_position();}
            auto section_limit=section_rows?max_block:meta_limit;
            auto skeleton=object([&](const S& key){
                return key=="sectionNotes"?notes(static_cast<std::uint32_t>(section)):value(section_limit);
            },section_limit);
            if(stage_section)stage_section(static_cast<std::uint32_t>(section),skeleton);
            else if(section_rows){
                section_digest.bytes(section%section_rows?",":"[");
                section_digest.bytes(skeleton);
                writer->append_section(static_cast<std::uint32_t>(section),skeleton);
            }else append(out,skeleton,meta_limit);
            ++section;
            bool last=peek()==']';
            if(!stage_section && section_rows && (last || section%section_rows==0))section_digest.bytes("]");
            if(last) {input->sbumpc();ch(out,']',meta_limit);return out;}
            expect(',');if(!section_rows && !stage_section)ch(out,',',meta_limit);
        }
    }
public:
    Parser(std::istream& input,Writer& w,RecordDigest& d,RecordDigest& sections,std::size_t rows):in(input),writer(&w),digest(d),section_digest(sections),section_rows(rows){}
    Parser(std::istream& input,RecordDigest& d,RecordDigest& sections,NoteVisitor note,StageSectionVisitor section,StageCursor* cursor=nullptr):
        in(input),writer(nullptr),stage_note(std::move(note)),stage_section(std::move(section)),stage_cursor(cursor),digest(d),section_digest(sections),section_rows(0){}
    S parse(const std::function<S()>& staged_sections={}) {
        bool song=false,found_notes=false;
        auto skeleton=object([&](const S& key) {
            if(key!="song") return value(meta_limit);
            song=true;
            return object([&](const S& field) {
                if(field!="notes") return value(meta_limit);
                found_notes=true;
                if(staged_sections){check(value(meta_limit)=="[]","stage root notes must be empty");return staged_sections();}
                return sections();
            },meta_limit);
        },meta_limit);
        check(song && found_notes && peek()==EOF && in.peek()==EOF && in.eof() && !in.bad(),"invalid Psych chart or trailing data");
        return skeleton;
    }
};
struct Temp {
    std::filesystem::path dir;
    explicit Temp(const std::filesystem::path& destination) {
        auto parent=destination.parent_path();if(parent.empty()) parent=".";
        std::random_device random;
        for(unsigned i=0;i<32;++i) {
            auto path=parent/(".ghx-write-"+std::to_string(random())+"-"+std::to_string(random()));
            if(std::filesystem::create_directory(path)) {dir=std::move(path);return;}
        }
        throw std::runtime_error("could not create temporary directory");
    }
    ~Temp(){std::error_code ec;std::filesystem::remove_all(dir,ec);}
};
}
S stage_skeleton(StageIndex& stage,Writer& writer,std::size_t section_rows,const NoteVisitor& note,
                 const std::function<void(std::uint32_t,V)>& section,U completed_sections){
    std::istringstream input{S(stage.root_json())};RecordDigest unused1,unused2;
    Parser parser(input,writer,unused1,unused2,section_rows);
    return parser.parse([&](){
        S skeletons="[";U count=0;
        for(U i=0;i<stage.chunks();++i)stage.visit_chunk(i,note,[&](std::uint32_t ordinal,V payload){
            check(ordinal==count,"stage section order mismatch");
            if(section)section(ordinal,payload);
            if(section_rows){if(count>=completed_sections)writer.append_section(ordinal,payload);}
            else{if(count)append(skeletons,",",limits::manifest_bytes());append(skeletons,payload,limits::manifest_bytes());}
            ++count;
        });
        check(count==stage.sections(),"stage section count mismatch");
        append(skeletons,"]",limits::manifest_bytes());return skeletons;
    });
}
using StageReplay=std::function<S(Writer&,RecordDigest&,RecordDigest&,std::size_t)>;
static U pack_json_impl(const std::filesystem::path& source,const std::filesystem::path& destination,WriterOptions options,const std::function<void()>& before_publish,const StageReplay& staged={}) {
    check(!std::filesystem::exists(destination),"destination already exists");
    Temp temp(destination);auto candidate=temp.dir/"chart.ghx";
    U total;RecordDigest source_records,source_sections;
    {
        std::ofstream out(candidate,std::ios::binary);check(bool(out),"cannot create temporary GHX");
        Writer writer(out,options);S skeleton;
        if(staged)skeleton=staged(writer,source_records,source_sections,options.section_rows);
        else{
            std::ifstream in(source,std::ios::binary);check(bool(in),"cannot open source JSON");
            Parser parser(in,writer,source_records,source_sections,options.section_rows);
            skeleton=parser.parse();
        }
        total=writer.finish(skeleton);
        out.close();check(bool(out),"could not close GHX");
    }
    // Compare the exact ordered record stream, not merely its count.
    RecordDigest decoded;
    if(options.indexed && !options.page_rows){
        // Block bytes are precisely the concatenation of the ordered
        // section/length/note triples supplied to the source hash.
        auto count=TemporalReader::verify_indexed_records(candidate,
            [&](V block){decoded.bytes(block);},options.max_notes);
        check(count==total,"verification failed");
    }else{
        Reader reader(candidate);
        check(reader.visit_all([&](const NoteRecord& n){decoded.add(n.section,n.json);},options.max_notes)==total,"verification failed");
        if(options.section_rows){
            RecordDigest decoded_sections;
            for(U i=0;i<reader.section_pages();++i)decoded_sections.bytes(reader.section_page_json(i));
            check(decoded_sections.finish()==source_sections.finish(),"ordered source section digest mismatch");
        }
    }
    check(decoded.finish()==source_records.finish(),"ordered source record digest mismatch");
    // Atomic no-overwrite publication on the same filesystem. Hard links must
    // be supported by the destination filesystem; no unsafe overwrite fallback.
    if(before_publish)before_publish();
    std::filesystem::create_hard_link(candidate,destination);
    return total;
}
U pack_json(const std::filesystem::path& source,const std::filesystem::path& destination,WriterOptions options) {
    return pack_json_impl(source,destination,std::move(options),{});
}

namespace {
std::array<unsigned char,32> source_digest(const std::filesystem::path& path) {
    std::ifstream in(path,std::ios::binary);
    check(bool(in),"cannot open source for fingerprint");
    std::unique_ptr<EVP_MD_CTX,decltype(&EVP_MD_CTX_free)> ctx(EVP_MD_CTX_new(),EVP_MD_CTX_free);
    check(bool(ctx) && EVP_DigestInit_ex(ctx.get(),EVP_sha256(),nullptr)==1,"SHA-256 init failed");
    std::array<char,65536> bytes{};
    while(in) {
        in.read(bytes.data(),static_cast<std::streamsize>(bytes.size()));
        auto n=in.gcount();
        if(n) check(EVP_DigestUpdate(ctx.get(),bytes.data(),static_cast<std::size_t>(n))==1,"SHA-256 update failed");
    }
    check(in.eof() && !in.bad(),"source fingerprint read failed");
    std::array<unsigned char,32> result{};
    unsigned size=0;
    check(EVP_DigestFinal_ex(ctx.get(),result.data(),&size)==1 && size==result.size(),"SHA-256 final failed");
    return result;
}
namespace fs=std::filesystem;
S binary_digest(V value){
    RecordDigest d;d.bytes(value);auto result=d.finish();
    return S(reinterpret_cast<const char*>(result.data()),result.size());
}
void journal_le(S& out,U value,unsigned n){for(unsigned i=0;i<n;++i)out.push_back(char((value>>(8*i))&255));}
U journal_int(V data,std::size_t offset,unsigned n){
    check(offset<=data.size() && n<=data.size()-offset,"short journal integer");
    U value=0;for(unsigned i=0;i<n;++i)value|=U(static_cast<unsigned char>(data[offset+i]))<<(8*i);return value;
}
void different(const fs::path& a,const fs::path& b){
    check(fs::weakly_canonical(a)!=fs::weakly_canonical(b),"checkpoint paths must differ");
    if(fs::exists(a) && fs::exists(b))check(!fs::equivalent(a,b),"aliased checkpoint paths");
}
// Read GXST v1 from Python; bounded event payloads, exact lexical bytes.
// The binding is a trusted local cache, not a signature.
class StagedInput {
    std::ifstream in;
    U end=0,notes=0,sections=0;
    S root,events_hash;
    S read(std::size_t n){
        check(n<=static_cast<std::uintmax_t>(std::numeric_limits<std::streamsize>::max()),"stage read exceeds process range");
        S value(n,'\0');check(bool(in.read(value.data(),static_cast<std::streamsize>(n))),"truncated GXST");return value;
    }
    void seek(U offset){
        check(offset<=U(std::numeric_limits<std::streamoff>::max()),"GXST seek exceeds native range");
        in.clear();in.seekg(static_cast<std::streamoff>(offset));check(bool(in),"GXST seek failed");
    }
    static S digest_string(RecordDigest& d){
        auto bytes=d.finish();return S(reinterpret_cast<const char*>(bytes.data()),bytes.size());
    }
public:
    StagedInput(const fs::path& path,const std::array<unsigned char,32>& source,U limit):in(path,std::ios::binary){
        check(bool(in),"cannot open GXST");
        in.seekg(0,std::ios::end);auto extent=in.tellg();
        check(extent>=std::streamoff(141),"truncated GXST");U length=static_cast<U>(extent);
        seek(0);auto header=read(40);
        check(V(header).substr(0,8)==V("GXST\x01\0\0\0",8) &&
              V(header).substr(8)==V(reinterpret_cast<const char*>(source.data()),source.size()),"GXST source mismatch");
        seek(length-100);auto footer=read(100);
        check(footer.substr(0,4)=="GXSE","invalid GXST footer");
        end=journal_int(footer,4,8);auto root_size=journal_int(footer,12,8);
        notes=journal_int(footer,20,8);sections=journal_int(footer,28,8);
        check(end>=40 && end<=length-100 && root_size>0 && root_size==length-100-end &&
              root_size<=limits::manifest_bytes() && notes<=limit && sections<=0x100000000ULL,"invalid GXST extent or budget");
        events_hash=footer.substr(36,32);seek(end);root=read(static_cast<std::size_t>(root_size));
        check(binary_digest(root)==footer.substr(68,32),"GXST root checksum mismatch");
        seek(40);RecordDigest h;U remaining=end-40;
        while(remaining){auto n=static_cast<std::size_t>(std::min<U>(remaining,1u<<20));h.bytes(read(n));remaining-=n;}
        check(digest_string(h)==events_hash,"GXST event checksum mismatch");
    }
    S replay(Writer& writer,RecordDigest& records,RecordDigest& metadata,std::size_t rows){
        std::istringstream root_input(root);
        Parser parser(root_input,writer,records,metadata,rows);
        return parser.parse([&](){
            seek(40);U pos=40,seen=0,section=0;bool has_notes=false;
            RecordDigest h;S skeletons="[";
            while(pos<end){
                check(end-pos>=13,"truncated GXST event");
                auto head=read(13);pos+=13;h.bytes(head);
                unsigned kind=static_cast<unsigned char>(head[0]);
                auto ordinal=journal_int(head,1,4),n=journal_int(head,5,8);
                check(kind<=1 && ordinal==section && n>0 && n<=end-pos &&
                      n<=(kind==0?max_note:limits::manifest_bytes()),"invalid GXST event");
                auto payload=read(static_cast<std::size_t>(n));pos+=n;h.bytes(payload);
                if(kind==0){
                    check(seen<notes,"GXST note count exceeded");
                    writer.append(static_cast<std::uint32_t>(ordinal),payload);
                    records.add(static_cast<std::uint32_t>(ordinal),payload);++seen;has_notes=true;
                }else{
                    // Full metadata syntax and section membership are checked
                    // by the ordinary Reader before publication.
                    check(section<sections && payload.front()=='{' && payload.back()=='}',"invalid GXST section");
                    if(rows){
                        metadata.bytes(section%rows?",":"[");metadata.bytes(payload);
                        writer.append_section(static_cast<std::uint32_t>(section),payload);
                        if((section+1)%rows==0 || section+1==sections)metadata.bytes("]");
                    }else{
                        if(section)append(skeletons,",",limits::manifest_bytes());
                        append(skeletons,payload,limits::manifest_bytes());
                    }
                    ++section;has_notes=false;
                }
            }
            check(seen==notes && section==sections && !has_notes && digest_string(h)==events_hash,
                  "GXST event count or digest mismatch");
            append(skeletons,"]",limits::manifest_bytes());return skeletons;
        });
    }
};
struct ResumeLock {
    fs::path path;
    explicit ResumeLock(fs::path p):path(std::move(p)){check(fs::create_directory(path),"checkpoint locked");}
    ~ResumeLock(){std::error_code ec;fs::remove(path,ec);}
};
struct PauseResume {};
class NativeJournal {
    fs::path path;
    std::unique_ptr<std::FILE,decltype(&std::fclose)> f{nullptr,std::fclose};
    U position=0,old_end=0;
    void open(bool existing){
#ifdef _WIN32
        f.reset(_wfopen(path.c_str(),existing?L"r+b":L"w+b"));
#else
        f.reset(std::fopen(path.c_str(),existing?"r+b":"w+b"));
#endif
        check(bool(f),"cannot open native journal");
    }
    void seek(U offset){
        check(offset<=U(std::numeric_limits<std::int64_t>::max()),"journal offset exceeds native range");
#ifdef _WIN32
        check(_fseeki64(f.get(),static_cast<std::int64_t>(offset),SEEK_SET)==0,"journal seek failed");
#else
        check(::fseeko(f.get(),static_cast<off_t>(offset),SEEK_SET)==0,"journal seek failed");
#endif
        position=offset;
    }
    void sync(){
        check(std::fflush(f.get())==0,"journal flush failed");
#ifdef _WIN32
        check(_commit(_fileno(f.get()))==0,"journal commit failed");
#else
        check(::fsync(fileno(f.get()))==0,"journal sync failed");
#endif
    }
    S read(std::size_t n){
        S result(n,'\0');check(std::fread(result.data(),1,n,f.get())==n,"truncated journal");position+=n;return result;
    }
    void write(V data){
        check(data.size()<=std::numeric_limits<U>::max()-position,"journal overflow");
        check(std::fwrite(data.data(),1,data.size(),f.get())==data.size(),"journal write failed");position+=data.size();
    }
    void repair(U offset){
        f.reset();fs::resize_file(path,offset);open(true);seek(offset);sync();
        old_end=offset;repaired=true;
    }
public:
    U reused=0,added=0;bool repaired=false;
    NativeJournal(const fs::path& p,const S& header):path(p){
        auto status=fs::symlink_status(path);
        bool existing=status.type()!=fs::file_type::not_found;
        if(existing)check(fs::is_regular_file(status),"checkpoint must be a regular file");
        open(existing);
        if(existing){
            old_end=fs::file_size(path);
            check(old_end>=header.size() && read(header.size())==header,"checkpoint source or settings mismatch");
        }else{write(header);sync();old_end=position;}
    }
    EncodedBlock encode(V raw,U rows,CompressionProfile profile,U stop_after){
        constexpr std::size_t header_size=77;
        const auto start=position;
        if(start<old_end){
            if(old_end-start<header_size)repair(start);
            else{
                auto frame=read(header_size);auto codec=static_cast<unsigned char>(frame[0]);
                auto count=journal_int(frame,1,4),size=journal_int(frame,5,4),stored=journal_int(frame,9,4);
                check((codec<=26 || codec==30 || codec==35 || codec==40) && size>0 && size<=max_block && count>0 && count<=size/8 &&
                    stored>0 && stored<=max_block,"invalid journal frame");
                if(stored>old_end-position)repair(start);
                else{
                    auto packed=read(static_cast<std::size_t>(stored));
                    check(count==rows && size==raw.size() && frame.substr(13,32)==binary_digest(raw) &&
                          frame.substr(45,32)==binary_digest(packed),"journal hash or source mismatch");
                    check(decode_block(codec,packed,static_cast<std::size_t>(size))==raw,"journal decoded source mismatch");
                    ++reused;return EncodedBlock{codec,std::move(packed)};
                }
            }
        }
        check(position>=old_end,"journal has unconsumed frames");
        // Positioning between reads and writes is required for update streams.
        seek(position);
        auto result=encode_block(raw,profile);
        check((result.codec<=26 || result.codec==30 || result.codec==35 || result.codec==40) && !result.payload.empty() && result.payload.size()<=max_block &&
              decode_block(result.codec,result.payload,raw.size())==raw,"new journal compression mismatch");
        S frame;frame.push_back(char(result.codec));journal_le(frame,rows,4);journal_le(frame,raw.size(),4);
        journal_le(frame,result.payload.size(),4);frame+=binary_digest(raw);frame+=binary_digest(result.payload);
        write(frame);write(result.payload);sync();++added;
        if(stop_after && added>=stop_after)throw PauseResume{};
        return result;
    }
    std::vector<S> recover_window(V raw,U rows){
        constexpr std::size_t head_size=48; // u64 rows, u32 raw size, u32 parts, SHA-256
        auto start=position;
        if(start>=old_end)return {};
        if(old_end-start<head_size){repair(start);return {};}
        auto head=read(head_size);auto count=journal_int(head,0,8),size=journal_int(head,8,4),parts=journal_int(head,12,4);
        check(count==rows && size==raw.size() && parts>=1 && parts<=4 &&
              head.substr(16,32)==binary_digest(raw),"journal window/source mismatch");
        std::vector<S> frames;std::size_t aggregate=0;
        for(U i=0;i<parts;++i){
            if(old_end-position<36){repair(start);return {};}
            auto desc=read(36);auto stored=journal_int(desc,0,4);
            check(stored>32 && stored<=max_block+52 && stored<=max_block+4*52-aggregate,"invalid journal frame extent");
            if(stored>old_end-position){repair(start);return {};}
            auto frame=read(static_cast<std::size_t>(stored));aggregate+=frame.size();
            check(desc.substr(4,32)==binary_digest(frame),"journal physical frame checksum mismatch");
            frames.push_back(std::move(frame));
        }
        ++reused;return frames;
    }
    void commit_window(V raw,U rows,const std::vector<S>& frames,U stop_after){
        check(position>=old_end && !frames.empty() && frames.size()<=4,"invalid window commit");
        seek(position);S head;journal_le(head,rows,8);journal_le(head,raw.size(),4);journal_le(head,frames.size(),4);head+=binary_digest(raw);
        write(head);
        for(const auto& frame:frames){S desc;journal_le(desc,frame.size(),4);desc+=binary_digest(frame);write(desc);write(frame);}
        sync();++added;
        if(stop_after && added>=stop_after)throw PauseResume{};
    }
    void finish(){check(position>=old_end,"journal contains excess frames");}
};
}
namespace {
void sync_stage_file(const fs::path& path){
#ifdef _WIN32
    std::unique_ptr<std::FILE,decltype(&std::fclose)> f(_wfopen(path.c_str(),L"r+b"),std::fclose);
    check(f && _commit(_fileno(f.get()))==0,"stage sync failed");
#else
    std::unique_ptr<std::FILE,decltype(&std::fclose)> f(std::fopen(path.c_str(),"r+b"),std::fclose);
    check(f && ::fsync(fileno(f.get()))==0,"stage sync failed");
#endif
}
void sync_stage_directory(const fs::path& path){
#ifndef _WIN32
    // Open the directory via the platform API, not a C stream.
    int fd=::open(path.c_str(),O_RDONLY);
    check(fd>=0,"stage directory open failed");
    int status=::fsync(fd);::close(fd);check(status==0,"stage directory sync failed");
#else
    (void)path;
#endif
}
void stage_replace(const fs::path& next,const fs::path& current){
#ifdef _WIN32
    check(MoveFileExW(next.c_str(),current.c_str(),MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)!=0,"stage state replacement failed");
#else
    fs::rename(next,current);
#endif
}
void stage_regular(const fs::path& path){
    check(fs::symlink_status(path).type()==fs::file_type::regular && fs::hard_link_count(path)==1,"stage checkpoint file must be private and regular");
}
void stage_outside(const fs::path& workspace,const fs::path& path){
    auto w=fs::weakly_canonical(workspace),p=fs::weakly_canonical(path);
    for(;;){check(w!=p,"stage input/output inside workspace");if(p==p.parent_path())break;p=p.parent_path();}
}
}
StageBuild build_stage_pair(const fs::path& source,const fs::path& stage,const fs::path& index,U target,U budget,
                           const fs::path& workspace,U stop_after){
    check(target==65536 || target==1048576 || target==8388608,"invalid GXSI target");
    different(source,stage);different(source,index);different(stage,index);
    check(fs::symlink_status(stage).type()==fs::file_type::not_found &&
          fs::symlink_status(index).type()==fs::file_type::not_found,"stage or index destination exists");
    check(!stop_after || !workspace.empty(),"stage pause requires a workspace");
    auto binding=source_digest(source);
    auto bytes=[](const std::array<unsigned char,32>& d){return S(reinterpret_cast<const char*>(d.data()),d.size());};
    auto hex=[](const std::array<unsigned char,32>& d){S out;constexpr char digits[]="0123456789abcdef";
        for(auto c:d){out+=digits[c>>4];out+=digits[c&15];}return out;};
    Temp st_temp(stage),ix_temp(index);auto st_path=st_temp.dir/"stage",ix_path=ix_temp.dir/"index",table_path=ix_temp.dir/"table";
    RecordDigest records,metadata,events,whole;
    auto chunk_hash=std::make_unique<RecordDigest>();
    StageBuild result;U pos=40,start=40,first_note=0,first_section=0;bool pending=false,initial=false;
    S root,footer,header("GXST\x01\0\0\0",8);header+=bytes(binding);
    auto write=[](std::ostream& out,V data){
        out.write(data.data(),static_cast<std::streamsize>(data.size()));check(bool(out),"stage write failed");
    };
    const bool resumable=!workspace.empty();
    StageCursor cursor;std::unique_ptr<ResumeLock> lock;
    auto prefix_path=resumable?workspace/"events.bin":st_path;
    auto state_path=workspace/"state.bin";
    U saved_pos=40,saved_notes=0,saved_sections=0,saved_chunks=0;
    S saved_hash;
    // State: magic, source fingerprint, 8 u64 fields, flag, prefix hash,
    // hash of all preceding state bytes. Trusted private workspace.
    const S state_magic("GXSJ\x01\0\0\0",8);
    bool existing=false;
    if(resumable){
        for(const auto& path:{source,stage,index})stage_outside(workspace,path);
        if(fs::symlink_status(workspace).type()==fs::file_type::not_found)check(fs::create_directory(workspace),"cannot create stage workspace");
        check(fs::symlink_status(workspace).type()==fs::file_type::directory,"stage workspace must be a regular directory");
        lock=std::make_unique<ResumeLock>(workspace/"lock");
        existing=fs::symlink_status(state_path).type()!=fs::file_type::not_found;
        if(existing){
            stage_regular(state_path);stage_regular(prefix_path);
            check(fs::file_size(state_path)==169,"invalid stage checkpoint state length");
            std::ifstream f(state_path,std::ios::binary);S state(169,'\0');
            check(bool(f.read(state.data(),169)) && V(state).substr(0,8)==state_magic &&
                  V(state).substr(8,32)==bytes(binding) && V(state).substr(137)==binary_digest(V(state).substr(0,137)),
                  "stage checkpoint state checksum or source mismatch");
            check(journal_int(state,40,8)==target && journal_int(state,48,8)==budget,"stage checkpoint settings mismatch");
            saved_pos=journal_int(state,56,8);saved_notes=journal_int(state,64,8);saved_sections=journal_int(state,72,8);
            cursor.section_start=journal_int(state,80,8);cursor.source_end=journal_int(state,88,8);saved_chunks=journal_int(state,96,8);
            check(journal_int(state,104,1)<=1,"invalid stage checkpoint flag");cursor.pending=state[104]!=0;cursor.sections=saved_sections;
            saved_hash=state.substr(105,32);
            check(saved_pos>=40 && saved_pos<=fs::file_size(prefix_path) && saved_notes<=budget && saved_sections<=0x100000000ULL &&
                  cursor.section_start<=cursor.source_end && cursor.source_end<=fs::file_size(source) &&
                  (saved_chunks?cursor.source_end>0:(!cursor.source_end && !cursor.section_start && !saved_notes && !saved_sections && !cursor.pending && saved_pos==40)),
                  "invalid stage checkpoint extent or cursor");
            // Authenticate the committed bytes before any truncation.
            RecordDigest verify;std::ifstream fprefix(prefix_path,std::ios::binary);U left=saved_pos;
            while(left){
                S data(static_cast<std::size_t>(std::min<U>(left,1u<<20)),'\0');
                check(bool(fprefix.read(data.data(),static_cast<std::streamsize>(data.size()))),"truncated stage checkpoint prefix");
                verify.bytes(data);left-=data.size();
            }
            check(bytes(verify.finish())==saved_hash,"stage checkpoint prefix hash mismatch");
        }else check(fs::symlink_status(prefix_path).type()==fs::file_type::not_found,"incomplete stage checkpoint initialization");
    }
    auto commit=[&](std::ofstream& out,U section_start,U source_end){
        if(!resumable)return;
        out.flush();check(bool(out),"stage checkpoint flush failed");sync_stage_file(prefix_path);
        S state=state_magic+bytes(binding);
        for(U n:{target,budget,pos,result.notes,result.sections,section_start,source_end,result.chunks})journal_le(state,n,8);
        state.push_back(char(pending));state+=bytes(whole.snapshot());state+=binary_digest(state);
        check(state.size()==169,"invalid stage checkpoint state");
        auto next=workspace/"state.next.bin";
        check(fs::symlink_status(next).type()==fs::file_type::not_found,"stale stage candidate state");
        struct Cleanup{fs::path p;~Cleanup(){std::error_code ec;fs::remove(p,ec);}}cleanup{next};
        {std::ofstream f(next,std::ios::binary);check(bool(f),"cannot write stage state");write(f,state);f.close();check(bool(f),"stage state close failed");}
        sync_stage_file(next);stage_replace(next,state_path);sync_stage_directory(workspace);
    };
    {
        std::ifstream in(source,std::ios::binary);
        std::ofstream out,table(table_path,std::ios::binary);
        check(bool(in)&&bool(table),"cannot create stage candidates");
        whole.bytes(header);
        auto flush=[&](){
            if(start==pos)return;
            S row;
            for(U n:{start,pos,first_note,result.notes,first_section,result.sections})journal_le(row,n,8);
            row.push_back(char(initial));row.push_back(char(pending));row+=bytes(chunk_hash->finish());
            check(row.size()==82 && result.chunks<std::numeric_limits<U>::max(),"GXSI row overflow");
            write(table,row);++result.chunks;start=pos;first_note=result.notes;first_section=result.sections;initial=pending;
            chunk_hash=std::make_unique<RecordDigest>();
        };
        auto event=[&](unsigned kind,std::uint32_t section,V payload,bool replay=false){
            check(section==result.sections && !payload.empty() &&
                  payload.size()<=(kind?limits::manifest_bytes():max_note),"invalid native stage event");
            S head(1,char(kind));journal_le(head,section,4);journal_le(head,payload.size(),8);
            check(pos<=std::numeric_limits<U>::max()-head.size() &&
                  payload.size()<=std::numeric_limits<U>::max()-pos-head.size(),"GXST offset overflow");
            if(!replay){write(out,head);write(out,payload);}
            events.bytes(head);events.bytes(payload);whole.bytes(head);whole.bytes(payload);
            chunk_hash->bytes(head);chunk_hash->bytes(payload);
            pos+=head.size()+payload.size();
            if(kind){
                S len;journal_le(len,payload.size(),8);metadata.bytes(len);metadata.bytes(payload);
                ++result.sections;pending=false;
            }else{
                check(result.notes<budget,"stage note budget exceeded");
                if(replay)records.add(section,payload);
                ++result.notes;pending=true;
            }
            if(pos-start>=target){
                flush();
                if(!replay && resumable){
                    auto source_end=in.tellg();check(source_end>=0,"stage source position unavailable");
                    commit(out,cursor.current_section_start,static_cast<U>(source_end));
                    ++result.new_chunks;
                    if(stop_after && result.new_chunks>=stop_after)throw PauseResume{};
                }
            }
        };
        if(existing){
            // Reconstruct streaming digests and the exact GXSI table from
            // committed stage events, without parsing old source notes.
            std::ifstream saved(prefix_path,std::ios::binary);S prefix(40,'\0');
            check(bool(saved.read(prefix.data(),40)) && prefix==header,"stage checkpoint header mismatch");
            while(pos<saved_pos){
                S head(13,'\0');check(saved_pos-pos>=13 && bool(saved.read(head.data(),13)),"truncated saved stage event");
                auto kind=journal_int(head,0,1),section=journal_int(head,1,4),n=journal_int(head,5,8);
                check(kind<=1 && n>0 && n<=saved_pos-pos-13 && n<=(kind?limits::manifest_bytes():max_note),"invalid saved event extent");
                S payload(static_cast<std::size_t>(n),'\0');check(bool(saved.read(payload.data(),static_cast<std::streamsize>(n))),"truncated saved stage payload");
                // Note grammar was validated before the checkpoint. The final
                // StageIndex verifier checks every saved event independently.
                event(static_cast<unsigned>(kind),static_cast<std::uint32_t>(section),payload,true);
            }
            check(pos==saved_pos && start==pos && result.notes==saved_notes && result.sections==saved_sections &&
                  result.chunks==saved_chunks && pending==cursor.pending && bytes(whole.snapshot())==saved_hash,
                  "stage checkpoint replay mismatch");
            saved.close();fs::resize_file(prefix_path,saved_pos);
            out.open(prefix_path,std::ios::binary|std::ios::app);
            result.recovered_chunks=result.chunks;result.recovered_notes=result.notes;
        }else{
            out.open(prefix_path,std::ios::binary);check(bool(out),"cannot create stage prefix");write(out,header);
            if(resumable)commit(out,0,0);
        }
        check(bool(out),"cannot append stage prefix");
        Parser parser(in,records,metadata,[&](const NoteRecord& n){
            check(result.notes<budget,"stage note budget exceeded");validate_note_json(n.json);event(0,n.section,n.json);
        },[&](std::uint32_t ordinal,V payload){event(1,ordinal,payload);},resumable?&cursor:nullptr);
        try{root=parser.parse();}catch(const PauseResume&){
            out.close();table.close();check(bool(out)&&bool(table),"stage pause close failed");
            check(source_digest(source)==binding,"source changed during staging");
            result.paused=true;result.stage_bytes=pos;return result;
        }
        check(!pending,"stage missing final section");
        flush();footer="GXSE";journal_le(footer,pos,8);journal_le(footer,root.size(),8);
        journal_le(footer,result.notes,8);journal_le(footer,result.sections,8);
        footer+=bytes(events.finish());footer+=binary_digest(root);
        check(footer.size()==100,"invalid native stage footer");
        if(!resumable){write(out,root);write(out,footer);}
        whole.bytes(root);whole.bytes(footer);
        out.close();table.close();check(bool(out)&&bool(table),"stage candidate close failed");
        if(resumable){
            // Never hard-link mutable workspace data into a published stage.
            fs::copy_file(prefix_path,st_path);
            std::ofstream final(st_path,std::ios::binary|std::ios::app);check(bool(final),"cannot finalize stage");
            write(final,root);write(final,footer);final.close();check(bool(final),"stage finalization close failed");
        }
    }
    result.stage_bytes=fs::file_size(st_path);auto stage_digest=whole.finish();
    {
        std::ofstream out(ix_path,std::ios::binary);std::ifstream table(table_path,std::ios::binary);
        check(bool(out)&&bool(table),"cannot create GXSI candidate");
        S head("GXSI\x01\0\0\0",8);journal_le(head,result.stage_bytes,8);
        head+=header;head+=footer;head+=bytes(stage_digest);journal_le(head,target,8);
        check(head.size()==196,"invalid GXSI header");RecordDigest hash;hash.bytes(head);write(out,head);
        std::array<char,65536> buffer{};
        while(table){table.read(buffer.data(),static_cast<std::streamsize>(buffer.size()));
            auto n=table.gcount();if(n){V data(buffer.data(),static_cast<std::size_t>(n));hash.bytes(data);write(out,data);}}
        check(table.eof()&&!table.bad(),"GXSI table read failed");
        S tail="GXIE";journal_le(tail,result.chunks,8);tail+=bytes(hash.finish());write(out,tail);
        out.close();check(bool(out),"GXSI close failed");
    }
    result.index_bytes=fs::file_size(ix_path);
    // Validate candidate wire format, then compare the independently
    // decoded exact ordered note and section streams to the parser outputs.
    {
        StageIndex reader(st_path,ix_path);auto scan=reader.verify(source,budget);
        check(scan.notes==result.notes && scan.sections==result.sections && scan.chunks==result.chunks &&
              reader.root_json()==root,"native stage roundtrip count or root mismatch");
        RecordDigest decoded,decoded_sections;
        for(U i=0;i<reader.chunks();++i)reader.visit_chunk(i,[&](const NoteRecord& n){decoded.add(n.section,n.json);},
            [&](std::uint32_t,V payload){S len;journal_le(len,payload.size(),8);decoded_sections.bytes(len);decoded_sections.bytes(payload);});
        auto expected=records.finish();
        check(decoded.finish()==expected && decoded_sections.finish()==metadata.finish(),"native stage roundtrip digest mismatch");
        result.record_sha256=hex(expected);
    }
    check(source_digest(source)==binding,"source changed during staging");
    sync_stage_file(st_path);sync_stage_file(ix_path);
    // No overwrite. Two different filenames cannot be published atomically
    // as a pair; on ordinary failure undo only our own first hard link.
    fs::create_hard_link(st_path,stage);
    try{fs::create_hard_link(ix_path,index);}
    catch(...){std::error_code ec;fs::remove(stage,ec);throw;}
    result.new_chunks=result.chunks-result.recovered_chunks;
    return result;
}
ResumeResult resume_pack_json(const fs::path& source,const fs::path& destination,const fs::path& journal,
                              WriterOptions options,U stop_after,const fs::path& stage){
    check(options.workers>=1 && options.workers<=4 && !options.models && !options.checkpoint_encoder &&
          !options.checkpoint_recover && !options.checkpoint_commit,"invalid native checkpoint options");
    const bool window_mode=options.adaptive_blocks || options.workers>1 || !stage.empty();
    different(source,destination);different(source,journal);different(destination,journal);
    check(fs::symlink_status(destination).type()==fs::file_type::not_found,"destination already exists");
    auto lock_path=journal;lock_path+=".lock";
    different(source,lock_path);different(destination,lock_path);
    if(!stage.empty()){different(stage,source);different(stage,destination);different(stage,journal);different(stage,lock_path);}
    ResumeLock lock(lock_path);
    auto fingerprint=source_digest(source);
    std::unique_ptr<StagedInput> staged;
    std::array<unsigned char,32> stage_fingerprint{};
    StageReplay replay;
    if(!stage.empty()){
        stage_fingerprint=source_digest(stage);
        staged=std::make_unique<StagedInput>(stage,fingerprint,options.max_notes);
        replay=[&](Writer& w,RecordDigest& r,RecordDigest& m,std::size_t rows){return staged->replay(w,r,m,rows);};
    }
    // Native lexical parser and encoder are deliberately a separate journal
    // namespace from Python. No ABI or platform-dependent struct dump.
    S header("GXNJ\x01\0\0\0",8);if(window_mode)header[4]=2;if(staged)header[4]=3;
    header.append(reinterpret_cast<const char*>(fingerprint.data()),fingerprint.size());
    for(U value:{U(options.profile),U(options.block_size),U(options.page_rows),U(options.indexed),
                 U(options.compact_blocks),U(options.compressed_manifest),U(options.section_rows),
                 U(options.directory_groups),options.max_notes})journal_le(header,value,8);
    if(window_mode)journal_le(header,U(options.adaptive_blocks),8);
    if(staged)header.append(reinterpret_cast<const char*>(stage_fingerprint.data()),stage_fingerprint.size());
    header+=binary_digest(header);
    NativeJournal saved(journal,header);ResumeResult result;
    options.reuse_identical_blocks=false;
    if(window_mode){
        options.checkpoint_recover=[&](V raw,U rows){return saved.recover_window(raw,rows);};
        options.checkpoint_commit=[&](V raw,U rows,const std::vector<S>& frames){saved.commit_window(raw,rows,frames,stop_after);};
    }else options.checkpoint_encoder=[&](V raw,U rows){return saved.encode(raw,rows,options.profile,stop_after);};
    auto unchanged=[&](){check(source_digest(source)==fingerprint,"source changed during compression");
        if(staged)check(source_digest(stage)==stage_fingerprint,"stage changed during compression");};
    try{
        result.notes=pack_json_impl(source,destination,options,[&](){saved.finish();unchanged();},replay);
    }catch(const PauseResume&){unchanged();result.paused=true;}
    result.reused_blocks=saved.reused;result.new_blocks=saved.added;result.repaired_tail=saved.repaired;
    return result;
}
GroupResult reframe_groups(const std::filesystem::path& source,const std::filesystem::path& destination,
                          std::vector<std::size_t> widths,U limit,bool force){
    check(!widths.empty() && !std::filesystem::exists(destination),"invalid widths or destination exists");
    for(auto w:widths)check(w==0 || w==16 || w==64 || w==256,"invalid group width");
    std::sort(widths.begin(),widths.end());widths.erase(std::unique(widths.begin(),widths.end()),widths.end());
    const auto fingerprint=source_digest(source);Temp temp(destination);
    auto winner=temp.dir/"best.ghx",candidate=temp.dir/"candidate.ghx";
    GroupResult result{};result.source_bytes=std::filesystem::file_size(source);result.bytes=result.source_bytes;result.width=-1;
    {
        Reader old(source);check(old.base_revision()>=4 && old.base_revision()<=7,"requires compact paged archive");
        RecordDigest expected;result.notes=old.visit_all([&](const NoteRecord& n){expected.add(n.section,n.json);},limit);
        auto digest=expected.finish();
        for(auto width:widths){
            {std::ofstream out(candidate,std::ios::binary);check(bool(out),"cannot create grouped candidate");
            write_grouped_archive(old,source,out,width);out.close();check(bool(out),"cannot close candidate");}
            {
                Reader next(candidate);RecordDigest actual;
                check(next.base_revision()==old.base_revision() && next.revision()==(width?8:old.base_revision()) &&
                      next.directory_group_width()==width && next.chart_json()==old.chart_json() &&
                      next.model_bank()==old.model_bank() && next.sections()==old.sections() &&
                      next.section_pages()==old.section_pages() && next.directory_pages()==old.directory_pages(),"grouped metadata mismatch");
                check(next.visit_all([&](const NoteRecord& n){actual.add(n.section,n.json);},limit)==result.notes &&
                      actual.finish()==digest,"grouped record digest mismatch");
                for(std::size_t i=0;i<old.directory_pages();++i)check(old.directory_entry(i)==next.directory_entry(i),"directory entry changed");
                for(U i=0;i<old.section_pages();++i){auto a=old.stored_section_page(i),b=next.stored_section_page(i);check(a.bytes==b.bytes && a.raw_size==b.raw_size,"section bytes changed");}
            }
            auto size=std::filesystem::file_size(candidate);result.candidates.emplace_back(width,size);
            if((force && result.width<0) || size<result.bytes){
                if(result.width>=0)std::filesystem::remove(winner);
                std::filesystem::rename(candidate,winner);result.bytes=size;result.width=static_cast<int>(width);
            }else std::filesystem::remove(candidate);
        }
    }
    check(source_digest(source)==fingerprint,"source changed");
    if(result.width<0){check(std::filesystem::copy_file(source,winner),"cannot copy source");check(source_digest(winner)==fingerprint,"source copy changed");}
    std::filesystem::create_hard_link(winner,destination);return result;
}

EditResult edit_archive(const std::filesystem::path& source,const std::filesystem::path& destination,
                        const std::filesystem::path& plan_path,WriterOptions options){
    check(!std::filesystem::exists(destination),"destination already exists");
    const auto fingerprint=source_digest(source);
    std::ifstream plan_file(plan_path,std::ios::binary);check(bool(plan_file),"cannot open edit plan");
    S plan_data(max_block+1,'\0');plan_file.read(plan_data.data(),static_cast<std::streamsize>(plan_data.size()));
    check(!plan_file.bad() && plan_file.eof() && plan_file.gcount()<=static_cast<std::streamsize>(max_block),"edit plan exceeds 8 MiB or read failed");
    plan_data.resize(static_cast<std::size_t>(plan_file.gcount()));auto plan=parse_edit_plan(plan_data);
    Temp temp(destination);auto candidate=temp.dir/"edited.ghx";EditResult result;
    {
        Reader old(source);
        {
            std::ofstream out(candidate,std::ios::binary);check(bool(out),"cannot create edited archive");
            result=write_edited_archive(old,out,plan,options);
            out.close();check(bool(out),"cannot close edited archive");
        }
        Reader edited(candidate);RecordDigest actual;
        check(edited.revision()==old.revision() && edited.base_revision()==old.base_revision() &&
              edited.directory_group_width()==old.directory_group_width() && edited.indexed()==old.indexed() &&
              edited.directory_page_rows()==old.directory_page_rows() &&
              edited.section_page_rows()==old.section_page_rows() && edited.sections()==old.sections() &&
              edited.chart_json()==old.chart_json(),"edited layout or metadata mismatch");
        if(old.base_revision()==5 || old.base_revision()==7)check(old.model_bank()==edited.model_bank(),"edited model bank mismatch");
        check(edited.visit_all([&](const NoteRecord& n){actual.add(n.section,n.json);},options.max_notes)==result.actual_notes &&
              actual.finish()==result.record_sha256,"edited ordered record digest mismatch");
        if(edited.revision()==2){
            StreamingOptions o;o.max_notes=options.max_notes;TemporalReader verified(candidate,o);
            check(verified.fully_verified() && verified.notes()==result.actual_notes,"edited index verification failed");
        }
        for(U i=0;i<old.section_pages();++i){
            auto a=old.stored_section_page(i),b=edited.stored_section_page(i);
            check(a.bytes==b.bytes && a.raw_size==b.raw_size,"edited section page changed");
        }
    }
    check(source_digest(source)==fingerprint,"source changed during editing");
    std::filesystem::create_hard_link(candidate,destination);return result;
}
TrainingResult pack_trained_json(const std::filesystem::path& source,const std::filesystem::path& destination,
                                 WriterOptions options,bool force){
    check(!std::filesystem::exists(destination),"destination already exists");
    check(!options.models,"training requires an untrained baseline");
    options.compact_blocks=true;if(!options.page_rows)options.page_rows=256;
    const auto fingerprint=source_digest(source);
    Temp temp(destination);auto baseline=temp.dir/"baseline.ghx",candidate=temp.dir/"trained.ghx";
    auto count=pack_json(source,baseline,options);
    check(source_digest(source)==fingerprint,"source changed during baseline pack");
    TrainingHistogram hist{};
    {
        Reader reader(baseline);U remaining=options.max_notes;
        for(std::size_t i=0;i<reader.blocks();++i){
            S raw;
            auto n=reader.visit_block(i,[&](const NoteRecord& note){
                for(auto value:{U(note.section),U(note.json.size())})
                    for(unsigned j=0;j<4;++j)raw.push_back(char((value>>(8*j))&255));
                raw.append(note.json);
            },remaining);
            check(n<=remaining,"training budget exceeded");remaining-=n;
            accumulate_training(hist,raw);
        }
        check(options.max_notes-remaining==count,"training count mismatch");
    }
    options.models=std::make_shared<const ModelBank>(normalize_training(hist));
    check(pack_json(source,candidate,options)==count,"trained note count mismatch");
    check(source_digest(source)==fingerprint,"source changed during training");
    auto before=std::filesystem::file_size(baseline),after=std::filesystem::file_size(candidate);
    bool selected=force || after<before;
    std::filesystem::create_hard_link(selected?candidate:baseline,destination);
    return {count,before,after,selected?after:before,
            options.section_rows?(selected?7u:6u):(selected?5u:4u)};
}
TrainingResult train_archive(const std::filesystem::path& source,const std::filesystem::path& destination,
                             U limit,bool force){
    check(!std::filesystem::exists(destination),"destination already exists");
    const auto fingerprint=source_digest(source);
    Temp temp(destination);auto candidate=temp.dir/"trained.ghx";
    U count;unsigned revision,target_revision;
    {
        Reader old(source);revision=old.revision();auto base=old.base_revision();
        check(base==4 || base==6,"training requires untrained base revision 4 or 6");
        target_revision=revision==8?8:base+1;
        RecordDigest expected,actual;
        count=old.visit_all([&](const NoteRecord& n){expected.add(n.section,n.json);},limit);
        {
            std::ofstream out(candidate,std::ios::binary);
            check(bool(out),"cannot create trained candidate");
            write_trained_archive(old,out,limit);
            out.close();check(bool(out),"cannot close trained candidate");
        }
        Reader trained(candidate);
        check(trained.revision()==target_revision && trained.base_revision()==base+1 &&
              trained.directory_group_width()==old.directory_group_width() && trained.blocks()==old.blocks() &&
              trained.indexed()==old.indexed() && trained.directory_page_rows()==old.directory_page_rows() &&
              trained.chart_json()==old.chart_json(),"trained root or layout mismatch");
        check(trained.visit_all([&](const NoteRecord& n){actual.add(n.section,n.json);},limit)==count &&
              expected.finish()==actual.finish(),"trained ordered record digest mismatch");
        check(trained.sections()==old.sections() && trained.section_pages()==old.section_pages() &&
              trained.section_page_rows()==old.section_page_rows(),"trained section layout mismatch");
        for(U i=0;i<old.section_pages();++i){
            auto a=old.stored_section_page(i),b=trained.stored_section_page(i);
            check(a.bytes==b.bytes && a.raw_size==b.raw_size,"trained section page changed");
        }
    }
    check(source_digest(source)==fingerprint,"source changed during training");
    auto before=std::filesystem::file_size(source),after=std::filesystem::file_size(candidate);
    bool selected=force || after<before;
    if(!selected){
        auto copy=temp.dir/"original.ghx";
        check(std::filesystem::copy_file(source,copy),"cannot copy original");
        check(source_digest(copy)==fingerprint,"source copy changed");
        std::filesystem::create_hard_link(copy,destination);
    }else std::filesystem::create_hard_link(candidate,destination);
    return {count,before,after,selected?after:before,selected?target_revision:revision};
}
OptimizationResult optimize_json(const std::filesystem::path& source,const std::filesystem::path& destination,
                                 WriterOptions options,std::vector<std::size_t> sizes,std::vector<std::size_t> page_targets,
                                 bool compare_segments,bool compare_headers,std::vector<std::size_t> section_targets,bool train,std::vector<std::size_t> group_targets) {
    check(!std::filesystem::exists(destination),"destination already exists");
    check(!options.models,"layout optimization requires an untrained bank");
    check(!sizes.empty() && sizes.size()<=16,"supply 1..16 block targets");
    std::sort(sizes.begin(),sizes.end());
    sizes.erase(std::unique(sizes.begin(),sizes.end()),sizes.end());
    for(auto n:sizes) check(n>0 && n<=max_block,"invalid block target");
    check(page_targets.size()<=8 && section_targets.size()<=8,"supply at most 8 page or section targets");
    std::sort(page_targets.begin(),page_targets.end());
    page_targets.erase(std::unique(page_targets.begin(),page_targets.end()),page_targets.end());
    for(auto width:page_targets)check(width<=4096,"invalid page target");
    std::sort(section_targets.begin(),section_targets.end());
    section_targets.erase(std::unique(section_targets.begin(),section_targets.end()),section_targets.end());
    for(auto width:section_targets)check(width && width<=4096,"invalid section target");
    for(auto g:group_targets)check(g==16 || g==64 || g==256,"invalid directory group target");
    std::sort(group_targets.begin(),group_targets.end());group_targets.erase(std::unique(group_targets.begin(),group_targets.end()),group_targets.end());
    const bool compare_layouts=!page_targets.empty();
    check(!options.section_rows || (section_targets.empty() && !compare_layouts &&
          !compare_headers && options.compact_blocks && options.page_rows),"section paging requires explicit compact layout");
    if(!compare_layouts)page_targets.push_back(options.page_rows);
    const bool paged=std::any_of(page_targets.begin(),page_targets.end(),[](auto n){return n>0;});
    check((section_targets.empty() && !train && group_targets.empty()) || paged,"section/training/group search requires paged targets");
    check(!options.compact_blocks || (!compare_headers && std::all_of(page_targets.begin(),page_targets.end(),
          [](auto n){return n>0;})),"conflicting compact layout search");
    const bool direct_compact=options.compact_blocks;
    const auto fixed_sections=options.section_rows;
    const auto fingerprint=source_digest(source);
    Temp temp(destination);
    auto candidate=temp.dir/"candidate.ghx",trained=temp.dir/"trained.ghx",winner=temp.dir/"winner.ghx";
    OptimizationResult best{};bool first=true;U tested=0;
    const auto strategies=compare_segments?std::vector<bool>{false,true}:std::vector<bool>{options.adaptive_blocks};
    auto consider=[&](const std::filesystem::path& path,U count,unsigned revision,std::size_t group_width=0,unsigned base=0){
        if(!base)base=revision;
        check(first || count==best.notes,"candidate note count mismatch");
        check(source_digest(source)==fingerprint,"source changed during optimization");
        auto bytes=std::filesystem::file_size(path);
        ++tested;
        // The loop is sorted by block size, page width, adaptive flag,
        // revision, and section width. Explicit tie key also handles
        // trained candidates visited immediately after each baseline.
        auto key=std::make_tuple(bytes,options.block_size,options.page_rows,options.adaptive_blocks,revision,options.section_rows,group_width,base);
        auto old=std::make_tuple(best.bytes,best.block_size,best.page_rows,best.adaptive,best.revision,best.section_rows,best.directory_groups,best.base_revision);
        if(first || key<old){
            if(!first)std::filesystem::remove(winner);
            std::filesystem::rename(path,winner);
            best={count,options.block_size,bytes,options.page_rows,revision,
                  options.compressed_manifest,options.adaptive_blocks,options.section_rows,0,group_width,base};
            first=false;
        }else std::filesystem::remove(path);
    };
    auto consider_all=[&](const std::filesystem::path& path,U count,unsigned revision){
        if(revision>=4 && revision<=7){
            auto grouped=temp.dir/"grouped.ghx";
            for(auto width:group_targets){
                auto report=reframe_groups(path,grouped,{width},options.max_notes,true);
                check(report.notes==count && report.width==static_cast<int>(width),"group candidate mismatch");
                consider(grouped,count,8,width,revision);
            }
        }
        consider(path,count,revision);
    };
    auto evaluate=[&](std::size_t section_width,bool compact){
        options.section_rows=section_width;options.compact_blocks=compact;
        auto count=pack_json(source,candidate,options);
        check(source_digest(source)==fingerprint,"source changed during optimization");
        unsigned revision=section_width?6u:options.page_rows?(compact?4u:3u):options.indexed?2u:1u;
        if(train && compact){
            auto report=train_archive(candidate,trained,options.max_notes,true);
            check(report.notes==count && report.revision==revision+1,"trained candidate mismatch");
            consider_all(trained,count,report.revision);
        }
        consider_all(candidate,count,revision);
    };
    for(auto n:sizes)for(auto width:page_targets)for(bool adaptive:strategies){
        options.block_size=n;options.page_rows=width;options.adaptive_blocks=adaptive;
        if(compare_layouts)options.compressed_manifest=true;
        if(fixed_sections){evaluate(fixed_sections,true);continue;}
        if(!width){evaluate(0,false);continue;}
        if(!direct_compact)evaluate(0,false);
        if(direct_compact || compare_headers || train || !group_targets.empty())evaluate(0,true);
        for(auto section_width:section_targets)evaluate(section_width,true);
    }
    check(!first && source_digest(source)==fingerprint,"final source verification failed");
    {
        Reader reader(winner);
        check(reader.revision()==best.revision && reader.base_revision()==best.base_revision && reader.directory_group_width()==best.directory_groups && reader.visit_all({},options.max_notes)==best.notes,
              "final winner verification failed");
        if(reader.revision()==2){
            StreamingOptions o;o.max_notes=options.max_notes;
            TemporalReader temporal(winner,o);
            check(temporal.fully_verified() && temporal.notes()==best.notes,"final index verification failed");
        }
    }
    std::filesystem::create_hard_link(winner,destination);
    best.candidates=tested;return best;
}

}
