#include "ghx/reader.hpp"
#include "ghx/codec.hpp"
#include "ghx/temporal.hpp"
#include <openssl/evp.h>
#include <memory>
#include <algorithm>
#include <deque>
#include <future>
#include "limits.hpp"
#include "note_shape.hpp"
#include <rapidjson/reader.h>
#include <rapidjson/memorystream.h>
#include <openssl/sha.h>
#include <array>
#include <charconv>
#include <limits>
#include <map>
#include <stdexcept>
#include <utility>
#include <zlib.h>

namespace ghx {
namespace {
using U=std::uint64_t;
using V=std::string_view;
void check(bool ok,const char* msg) { if(!ok) throw std::runtime_error(msg); }
U le(V data,std::size_t offset,unsigned n) {
    check(offset<=data.size() && n<=data.size()-offset,"short integer");
    U x=0; for(unsigned i=0;i<n;++i) x|=U(static_cast<unsigned char>(data[offset+i]))<<(8*i);
    return x;
}
std::string read(std::ifstream& f,std::size_t n) {
    check(n<=static_cast<std::uintmax_t>(std::numeric_limits<std::streamsize>::max()) && n<=std::string().max_size(),"read exceeds process range");
    std::string result(n,'\0');
    check(bool(f.read(result.data(),static_cast<std::streamsize>(n))),"truncated file");
    return result;
}
void seek(std::ifstream& f,U pos) {
    check(pos<=U(std::numeric_limits<std::streamoff>::max()),"file offset exceeds native range");
    f.clear(); f.seekg(static_cast<std::streamoff>(pos),std::ios::beg);
    check(bool(f),"seek failed");
}
void hash(V data,V expected) {
    std::array<unsigned char,SHA256_DIGEST_LENGTH> digest{};
    check(expected.size()==digest.size(),"invalid hash length");
    check(SHA256(reinterpret_cast<const unsigned char*>(data.data()),data.size(),digest.data())!=nullptr,
          "SHA-256 failure");
    check(V(reinterpret_cast<const char*>(digest.data()),digest.size())==expected,"SHA-256 mismatch");
}
struct Node {
    enum Type { Null, Boolean, String, Number, Array, Object } type=Null;
    std::string text;
    std::vector<Node> array;
    std::map<std::string,Node> object;
    const Node& at(const char* key) const {
        check(type==Object,"expected JSON object");
        auto it=object.find(key); check(it!=object.end(),"missing JSON key"); return it->second;
    }
};
// Some RapidJSON builds accept a low UTF-16 surrogate on its own.
// Check pairs before decoding. A quoted backslash consumes its partner,
// so the literal text "\\uDC00" remains valid JSON. The parser checks
// the four hex digits and all other JSON syntax.
void check_json_text(V data) {
    check(data.find('\0')==V::npos,"embedded NUL in JSON");
    auto surrogate=[&](std::size_t p) {
        if(data.size()-p<6 || data[p]!='\\' || data[p+1]!='u' ||
           (data[p+2]!='D' && data[p+2]!='d'))return 0;
        const char c=data[p+3];
        if(c=='8'||c=='9'||c=='A'||c=='a'||c=='B'||c=='b')return 1;
        return ((c>='C' && c<='F') || (c>='c' && c<='f'))?2:0;
    };
    for(std::size_t p=0;(p=data.find('\\',p))!=V::npos;){
        const int kind=surrogate(p);
        if(!kind){p+=2;continue;}
        check(kind==1 && surrogate(p+6)==2,"invalid JSON surrogate pair");
        p+=12;
    }
}
struct Handler : rapidjson::BaseReaderHandler<rapidjson::UTF8<>,Handler> {
    struct Frame { Node node; std::string key; bool has_key=false; };
    std::vector<Frame> stack;
    Node root;
    bool got_root=false;
    std::size_t nodes=0,max_nodes=4000000;
    bool put(Node node) {
        if(nodes>=max_nodes || ++nodes>max_nodes) return false;
        if(stack.empty()) {
            if(got_root) return false;
            root=std::move(node); got_root=true; return true;
        }
        auto& f=stack.back();
        if(f.node.type==Node::Array) { f.node.array.push_back(std::move(node)); return true; }
        if(!f.has_key) return false;
        f.has_key=false;
        return f.node.object.emplace(std::move(f.key),std::move(node)).second;
    }
    bool Null() { return put(Node{}); }
    bool Bool(bool value) { Node n; n.type=Node::Boolean; n.text=value?"true":"false"; return put(std::move(n)); }
    bool String(const char* s,rapidjson::SizeType n,bool) {
        Node v; v.type=Node::String; v.text.assign(s,n); return put(std::move(v));
    }
    bool RawNumber(const char* s,rapidjson::SizeType n,bool) {
        Node v; v.type=Node::Number; v.text.assign(s,n); return put(std::move(v));
    }
    bool Int(int) { return false; }
    bool Uint(unsigned) { return false; }
    bool Int64(std::int64_t) { return false; }
    bool Uint64(std::uint64_t) { return false; }
    bool Double(double) { return false; }
    bool start(Node::Type type) {
        if(stack.size()>=128) return false;
        Frame f; f.node.type=type; stack.push_back(std::move(f)); return true;
    }
    bool StartObject() { return start(Node::Object); }
    bool StartArray() { return start(Node::Array); }
    bool Key(const char* s,rapidjson::SizeType n,bool) {
        if(stack.empty() || stack.back().has_key || stack.back().node.type!=Node::Object) return false;
        auto& f=stack.back(); f.key.assign(s,n); f.has_key=true;
        return f.node.object.find(f.key)==f.node.object.end();
    }
    bool end(Node::Type type) {
        if(stack.empty() || stack.back().node.type!=type || stack.back().has_key) return false;
        Node v=std::move(stack.back().node); stack.pop_back(); return put(std::move(v));
    }
    bool EndObject(rapidjson::SizeType) { return end(Node::Object); }
    bool EndArray(rapidjson::SizeType) { return end(Node::Array); }
};
// Older RapidJSON versions may reject large finite JSON number tokens
// even in numbers-as-strings mode. Keep the fast SAX path, and fall back
// only on its explicit numeric magnitude error. Never round a token.
class LexicalParser {
    V data;std::size_t pos=0,nodes=0,budget;
    char peek() const {return pos<data.size()?data[pos]:'\0';}
    static bool digit(char ch){return ch>='0' && ch<='9';}
    void space(){while(peek()==' ' || peek()=='\t' || peek()=='\r' || peek()=='\n')++pos;}
    void expect(char ch){space();check(peek()==ch,"invalid JSON punctuation");++pos;}
    std::string string(){
        space();auto start=pos;expect('"');
        while(true){
            check(pos<data.size(),"unterminated JSON string");
            auto ch=static_cast<unsigned char>(data[pos++]);
            check(ch>=32,"invalid JSON string control");
            if(ch=='"')break;
            if(ch=='\\'){check(pos<data.size(),"truncated JSON escape");++pos;}
        }
        auto token=data.substr(start,pos-start);
        check_json_text(token);
        rapidjson::MemoryStream stream(token.data(),token.size());
        rapidjson::Reader reader;Handler h;h.max_nodes=1;
        check(bool(reader.Parse<rapidjson::kParseValidateEncodingFlag>(stream,h)) &&
              stream.Tell()==token.size() && h.got_root && h.root.type==Node::String,
              "invalid JSON string encoding");
        return std::move(h.root.text);
    }
    void literal(V token){
        check(data.substr(pos,token.size())==token,"invalid JSON literal");pos+=token.size();
    }
    Node value(unsigned depth){
        space();check(depth<=128 && nodes<budget,"JSON resource limit");++nodes;
        Node result;char ch=peek();
        if(ch=='[' || ch=='{'){
            check(depth<128,"JSON depth exceeds limit");
            const bool object=ch=='{';char end=object?'}':']';++pos;
            result.type=object?Node::Object:Node::Array;
            space();if(peek()==end){++pos;return result;}
            while(true){
                if(object){
                    auto key=string();expect(':');auto member=value(depth+1);
                    check(result.object.emplace(std::move(key),std::move(member)).second,"duplicate JSON key");
                }else result.array.push_back(value(depth+1));
                space();if(peek()==end){++pos;return result;}expect(',');
            }
        }
        if(ch=='"'){result.type=Node::String;result.text=string();return result;}
        if(ch=='n'){literal("null");return result;}
        if(ch=='t' || ch=='f'){result.type=Node::Boolean;result.text=ch=='t'?"true":"false";literal(result.text);return result;}
        auto start=pos;
        if(ch=='-')++pos;
        check(digit(peek()),"invalid JSON number");
        if(peek()=='0')++pos;
        else while(digit(peek()))++pos;
        if(peek()=='.'){++pos;check(digit(peek()),"empty decimal fraction");while(digit(peek()))++pos;}
        if(peek()=='e' || peek()=='E'){
            ++pos;if(peek()=='+' || peek()=='-')++pos;
            check(digit(peek()),"empty decimal exponent");while(digit(peek()))++pos;
        }
        result.type=Node::Number;result.text.assign(data.substr(start,pos-start));return result;
    }
public:
    LexicalParser(V input,std::size_t limit):data(input),budget(limit){}
    std::vector<EditOperation> edits();
    Node parse(){auto root=value(0);space();check(pos==data.size(),"trailing JSON bytes");return root;}
    std::string member(const char* name){
        expect('{');space();
        while(peek()!='}'){
            auto key=string();expect(':');space();auto start=pos;
            value(1);
            if(key==name)return std::string(data.substr(start,pos-start));
            space();if(peek()=='}')break;expect(',');
        }
        throw std::runtime_error("missing root member");
    }
};
Node parse(V data,std::size_t node_budget=4000000) {
    check_json_text(data);
    {
        rapidjson::MemoryStream stream(data.data(),data.size());
        rapidjson::Reader reader; Handler h;h.max_nodes=node_budget;
        constexpr unsigned flags=rapidjson::kParseNumbersAsStringsFlag |
            rapidjson::kParseValidateEncodingFlag | rapidjson::kParseIterativeFlag;
        auto parsed=reader.Parse<flags>(stream,h);
        if(parsed){
            check(stream.Tell()==data.size() && h.got_root && h.stack.empty(),"invalid JSON extent");
            return std::move(h.root);
        }
        check(parsed.Code()==rapidjson::kParseErrorNumberTooBig,"invalid or unsupported JSON");
    }
    return LexicalParser(data,node_budget).parse();
}
// Repeated flat section headers can dominate small charts. Validate each
// distinct scalar-only skeleton once, charge every occurrence and retain
// only its sectionNotes presence. The original JSON stays intact for export.
Node flat_manifest(V data,std::size_t budget,std::vector<bool>& sections) {
    constexpr V prefix=R"({"chart":{"song":{)";
    constexpr V key=R"("notes":[)";
    const auto at=data.find(key);
    if(data.size()>(1u<<20) || data.substr(0,prefix.size())!=prefix ||
       at==V::npos || at<prefix.size() || (at!=prefix.size() && data[at-1]!=',') ||
       data.substr(prefix.size(),at-prefix.size()).find_first_of("{}[]\\")!=V::npos)
        return parse(data,budget);
    const auto begin=at+key.size();
    std::size_t p=begin,left=budget;
    std::vector<bool> layout;
    struct Shape { V text; std::size_t nodes; bool present; };
    std::vector<Shape> seen;
    while(p<data.size() && data[p]=='{'){
        const auto end=data.find('}',p);
        if(end==V::npos || end-p>4096)break;
        const auto text=data.substr(p,end+1-p);
        auto it=std::find_if(seen.begin(),seen.end(),[&](const auto& shape){return shape.text==text;});
        if(it==seen.end()){
            if(seen.size()>=8 || std::count(text.begin(),text.end(),'"')%2 || text.find_first_of("{\\",1)!=V::npos)break;
            const auto section=parse(text,left);
            bool present=false;
            for(const auto& item:section.object){
                if(item.first=="sectionNotes"){
                    check(item.second.type==Node::Array && item.second.array.empty(),"invalid section skeleton");
                    present=true;
                }else if(item.second.type==Node::Array || item.second.type==Node::Object)
                    return parse(data,budget);
            }
            seen.push_back({text,1+section.object.size(),present});
            it=seen.end()-1;
        }
        check(it->nodes<=left,"manifest exceeds node budget");
        left-=it->nodes;
        layout.push_back(it->present);
        p=end+1;
        if(p<data.size() && data[p]==']' && layout.size()>seen.size()){
            std::string envelope(data.substr(0,begin));
            envelope.append(data.substr(p));
            auto root=parse(envelope,left);
            const auto& notes=root.at("chart").at("song").at("notes");
            check(notes.type==Node::Array && notes.array.empty(),"invalid chart sections");
            sections=std::move(layout);
            return root;
        }
        if(p==data.size() || data[p]!=',')break;
        ++p;
    }
    return parse(data,budget);
}
U unsigned_number(const Node& n) {
    check(n.type==Node::Number && !n.text.empty() && n.text.front()!='-', "expected unsigned integer");
    U x=0; auto r=std::from_chars(n.text.data(),n.text.data()+n.text.size(),x);
    check(r.ec==std::errc{} && r.ptr==n.text.data()+n.text.size(),"integer exceeds native uint64 range");
    return x;
}
std::vector<EditOperation> LexicalParser::edits(){
    expect('{');check(string()=="operations","invalid edit plan key");expect(':');expect('[');
    std::vector<EditOperation> result;std::size_t encoded=0;
    space();
    while(peek()!=']'){
        check(result.size()<100000,"too many edit operations");
        expect('{');space();Node op;op.type=Node::Object;std::string note;
        while(peek()!='}'){
            auto key=string();expect(':');space();auto start=pos;
            auto member=value(3);
            if(key=="note"){
                // Preserve spelling and key order, removing only JSON whitespace outside strings.
                bool quoted=false,escaped=false;
                for(char ch:data.substr(start,pos-start)){
                    if(quoted){note.push_back(ch);if(escaped)escaped=false;
                        else if(ch=='\\')escaped=true;else if(ch=='"')quoted=false;}
                    else if(ch=='"'){quoted=true;note.push_back(ch);}
                    else if(ch!=' ' && ch!='\t' && ch!='\r' && ch!='\n')note.push_back(ch);
                }
            }
            check(op.object.emplace(std::move(key),std::move(member)).second,"duplicate edit key");
            space();if(peek()=='}')break;expect(',');space();
            check(peek()!='}',"trailing edit comma");
        }
        expect('}');auto& kind=op.at("op");check(kind.type==Node::String,"invalid edit operation");
        EditOperation item{};item.index=unsigned_number(op.at("index"));
        if(kind.text=="delete"){
            check(op.object.size()==2,"invalid delete operation");item.kind=EditOperation::Kind::erase;
        }else{
            check(kind.text=="insert" || kind.text=="replace","unknown edit operation");
            check(op.object.size()==4 && op.at("note").type==Node::Array,"invalid edit operation fields");
            item.kind=kind.text=="insert"?EditOperation::Kind::insert:EditOperation::Kind::replace;
            auto section=unsigned_number(op.at("section"));
            check(section<=0xffffffffULL && !note.empty() && note.size()<=max_note,"invalid edit record");
            check(note.size()+8<=max_block-encoded,"encoded edits exceed 8 MiB");
            encoded+=note.size()+8;item.section=static_cast<std::uint32_t>(section);item.note=std::move(note);
        }
        result.push_back(std::move(item));space();if(peek()==']')break;
        expect(',');space();check(peek()!=']',"trailing edit comma");
    }
    expect(']');expect('}');space();check(pos==data.size(),"trailing edit data");return result;
}
// Compact triples with an optional null, single digit or plain ASCII type. Escapes, Unicode,
// extended metadata and unusual numbers keep the full JSON parser.
bool compact_note(V data) {
    if(data.size()<7 || data.size()>64 || data.front()!='[' || data.back()!=']')return false;
    std::size_t p=1;
    // The final bracket is a non-digit sentinel. Never advance past it while
    // scanning a number, including a minus or a fraction with missing digits.
    auto digits=[&](){
        const auto start=p;
        while(data[p]>='0' && data[p]<='9')++p;
        return p!=start;
    };
    for(unsigned i=0;i<3;++i){
        if(data[p]=='-')++p;
        if(data[p]=='0')++p;
        else if(!digits())return false;
        if(i!=1 && data[p]=='.'){
            ++p;
            if(!digits())return false;
        }
        if(i<2 && data[p]==','){++p;continue;}
        if(i==2 && p==data.size()-1)return true;
        if(i!=1 && (data[p]=='e' || data[p]=='E')){
            ++p;
            if(data[p]=='+' || data[p]=='-')++p;
            const auto start=p;
            if(!digits() || p-start>2)return false;
        }
        if(i<2){
            if(data[p]!=',')return false;
            ++p;
        }
    }
    if(p==data.size()-1)return true;
    if(data.substr(p)==",null]" ||
       (data.size()-p==3 && data[p]==',' && data[p+1]>='0' && data[p+1]<='9'))return true;
    if(data.size()-p<4 || data[p]!=',' || data[p+1]!='"' || data[data.size()-2]!='"')return false;
    for(p+=2;p<data.size()-2;++p){
        const auto c=static_cast<unsigned char>(data[p]);
        if(c<0x20 || c>0x7e || c=='"' || c=='\\')return false;
    }
    return true;
}
}
bool detail::validate_shape(std::string_view data) {
    if(compact_note(data))return true;
    auto n=parse(data);
    check(n.type==Node::Array && n.array.size()>=3 &&
          n.array[0].type==Node::Number && n.array[1].type==Node::Number &&
          n.array[1].text.find_first_of(".eE")==std::string::npos &&
          n.array[2].type==Node::Number,"invalid note fields");
    return false;
}
void validate_note_json(V data) { detail::validate_shape(data); }
std::vector<bool> chart_section_layout(V data, std::size_t max_nodes) {
    auto root = parse(data, max_nodes);
    const auto& sections = root.at("song").at("notes");
    check(sections.type == Node::Array, "invalid projected sections");
    std::vector<bool> result;
    result.reserve(sections.array.size());
    for (const auto& section : sections.array) {
        check(section.type == Node::Object, "invalid projected section");
        const auto it = section.object.find("sectionNotes");
        const bool present = it != section.object.end();
        check(!present || (it->second.type == Node::Array && it->second.array.empty()),
              "nonempty projected notes");
        result.push_back(present);
    }
    return result;
}
void validate_json_object(V data,std::size_t max_nodes) {
    check(max_nodes && parse(data,max_nodes).type==Node::Object,"expected bounded JSON object");
}
std::vector<EditOperation> parse_edit_plan(V data){
    check(!data.empty() && data.size()<=max_block && data.find('\0')==V::npos,"invalid edit plan extent");
    auto result=LexicalParser(data,4000000).edits();
    for(const auto& item:result)if(item.kind!=EditOperation::Kind::erase)validate_note_json(item.note);
    return result;
}
Reader::Reader(const std::filesystem::path& path,bool trust_directory,U logical_size):file_(path,std::ios::binary),trusted_directory_(trust_directory) {
    check(bool(file_),"cannot open GHX");
    file_.seekg(0,std::ios::end);
    auto end=file_.tellg(); check(end>=std::streampos(60),"truncated GHX");
    U size=static_cast<U>(static_cast<std::streamoff>(end));
    if(logical_size){check(logical_size>=60 && logical_size<=size,"invalid logical archive extent");size=logical_size;}
    seek(file_,0); auto header=read(file_,8);
    auto revision=le(header,4,4);
    check(V(header).substr(0,4)=="GHX1" && (revision==1 || revision==2 || revision==3 || revision==4 || revision==5 || revision==6 || revision==7 || revision==8),"unsupported GHX header");
    wire_revision_=revision_=static_cast<unsigned>(revision);
    seek(file_,size-52); auto footer=read(file_,52);
    auto tag=V(footer).substr(0,4);
    check(revision_>=3?tag==(revision_==8?"GHP8":revision_==7?"GHP7":revision_==6?"GHP6":revision_==5?"GHP5":revision_==4?"GHP4":"GHP3"):(tag=="GHXE" || tag=="GHXZ" || tag=="GHXD"),"invalid GHX footer");
    manifest_offset_=le(footer,4,8); U length=le(footer,12,8);
    check(manifest_offset_>=8 && manifest_offset_<=size-52 && length>0 &&
          length<=limits::manifest_bytes()+(revision_>=3?9u:0u) && length==size-52-manifest_offset_,"invalid manifest bounds");
    seek(file_,manifest_offset_); manifest_=read(file_,static_cast<std::size_t>(length));
    hash(manifest_,V(footer).substr(20,32));
    bool root_compressed=false;
    if(revision_>=3) {
        check(manifest_.size()>9,"truncated root envelope");
        auto mode=static_cast<unsigned char>(manifest_[0]);auto n=le(manifest_,1,8);
        check(mode<=1 && n>0 && n<=limits::manifest_bytes() &&
              (mode?manifest_.size()-9<n:manifest_.size()-9==n),"invalid root envelope");
        root_compressed=mode==1;
        if(!root_compressed)manifest_.erase(0,9);
    }
    const bool preset=tag=="GHXD";
    if(tag=="GHXZ" || preset || root_compressed) {
        auto prefix=root_compressed?9u:4u;
        check(manifest_.size()>prefix,"truncated compressed manifest");
        auto n=le(manifest_,root_compressed?1:0,root_compressed?8:4);
        check(n>0 && n<=limits::manifest_bytes(),"invalid expanded manifest size");
        std::string raw(std::size_t(n)+1,'\0');
        z_stream z{};
        check(inflateInit(&z)==Z_OK,"manifest zlib init failed");
        // zlib's uInt and total_out may be 32-bit; use chunked accounting.
        std::size_t input=prefix,output=0;
        bool installed=false;
        int r=Z_OK;
        while(r==Z_OK) {
            if(!z.avail_in && input<manifest_.size()) {
                auto k=std::min<std::size_t>(1u<<20,manifest_.size()-input);
                z.next_in=reinterpret_cast<Bytef*>(manifest_.data()+input);
                z.avail_in=static_cast<uInt>(k);input+=k;
            }
            if(output>=raw.size())break;
            auto k=std::min<std::size_t>(1u<<20,raw.size()-output);
            z.next_out=reinterpret_cast<Bytef*>(raw.data()+output);
            z.avail_out=static_cast<uInt>(k);
            auto before=z.avail_in;
            r=inflate(&z,Z_NO_FLUSH);
            auto made=k-z.avail_out;output+=made;
            if(r==Z_NEED_DICT && preset && !installed){
                r=inflateSetDictionary(&z,reinterpret_cast<const Bytef*>(manifest_dictionary.data()),
                                       static_cast<uInt>(manifest_dictionary.size()));
                installed=r==Z_OK;
                continue;
            }
            if(r==Z_OK && !made && before==z.avail_in)break;
        }
        bool ok=r==Z_STREAM_END && installed==preset && z.avail_in==0 && input==manifest_.size() && output==n;
        inflateEnd(&z);
        check(ok,"invalid compressed manifest");
        raw.resize(std::size_t(n));manifest_=std::move(raw);
    }
    auto root=revision_<=2 ? flat_manifest(manifest_,limits::manifest_nodes(),section_notes_)
                           : parse(manifest_,limits::manifest_nodes());
    if(wire_revision_==8){
        auto base=unsigned_number(root.at("base_revision"));auto width=unsigned_number(root.at("directory_groups"));
        check(base>=4 && base<=7 && (width==16 || width==64 || width==256),"invalid grouped layout");
        revision_=static_cast<unsigned>(base);group_width_=static_cast<std::size_t>(width);
    }
    check(root.type==Node::Object && root.object.size()==(revision_==7?14u:revision_==6?13u:revision_==5?9u:revision_>=3?8u:revision_==2?4u:3u)+(wire_revision_==8?2u:0u),"invalid manifest schema");
    total_=unsigned_number(root.at("notes"));
    if(revision_==5 || revision_==7){
        const auto& bank=root.at("models");check(bank.type==Node::Array && bank.array.size()==5,"invalid model bank");
        for(unsigned i=0;i<5;++i){const auto& model=bank.array[i];
            check(model.type==Node::Array && model.array.size()==256,"invalid model table");U sum=0;
            for(unsigned b=0;b<256;++b){auto f=unsigned_number(model.array[b]);check(f>0 && f<=4096-sum,"invalid model frequency");sum+=f;models_[i][b]=static_cast<unsigned>(f);}
            check(sum==4096,"invalid model sum");
        }
    }
    if(revision_>=3) {
        auto root_pos=manifest_offset_;
        auto block_count=unsigned_number(root.at("blocks"));
        auto rows=unsigned_number(root.at("page_rows"));
        manifest_offset_=unsigned_number(root.at("block_end"));
        directory_=unsigned_number(root.at("directory"));
        const auto& indexed=root.at("indexed");
        check(indexed.type==Node::Boolean,"invalid paged index flag");
        paged_indexed_=indexed.text=="true";
        check(rows>=1 && rows<=4096 && block_count<=std::numeric_limits<std::size_t>::max() &&
              manifest_offset_>=8 && manifest_offset_<=directory_ && directory_<=root_pos &&
              block_count<=(manifest_offset_-8)/(revision_>=4?36:53) && block_count<=total_ &&
              (block_count || (manifest_offset_==8 && total_==0)),"invalid paged layout");
        paged_blocks_=static_cast<std::size_t>(block_count);page_rows_=static_cast<std::size_t>(rows);
        page_count_=paged_blocks_/page_rows_+(paged_blocks_%page_rows_!=0);
        U directory_end=revision_>=6?unsigned_number(root.at("section_start")):root_pos;
        directory_end_=directory_end;
        check(directory_<=directory_end && directory_end<=root_pos,"invalid directory extent");
        if(group_width_){
            group_count_=page_count_/group_width_+(page_count_%group_width_!=0);
            check(group_count_<= (directory_end-directory_)/48 && (group_count_ || directory_end==directory_),"invalid group table extent");
        }else check((directory_end-directory_)%56==0 && (directory_end-directory_)/56==page_count_,
              "invalid paged directory extent");
        const auto& digest=root.at("directory_sha256");
        check(digest.type==Node::String && digest.text.size()==64,"invalid directory hash");
        std::unique_ptr<EVP_MD_CTX,decltype(&EVP_MD_CTX_free)> ctx(EVP_MD_CTX_new(),EVP_MD_CTX_free);
        check(ctx && EVP_DigestInit_ex(ctx.get(),EVP_sha256(),nullptr)==1,"directory hash init failed");
        U next=manifest_offset_,previous=7;std::array<unsigned char,32> bytes{};unsigned len=0;
        std::string hex;constexpr char alphabet[]="0123456789abcdef";
        if(!trusted_directory_){
        if(group_width_){
            U relative=U(group_count_)*48;
            for(std::size_t i=0;i<group_count_;++i){
                seek(file_,directory_+U(i)*48);auto entry=read(file_,48);
                check(EVP_DigestUpdate(ctx.get(),entry.data(),entry.size())==1,"group table hash failed");
                auto pos=le(entry,0,8),stored=le(entry,8,4),raw=le(entry,12,4);
                check(pos==relative && relative<=directory_end_-directory_ && stored>0 && stored<=raw && raw<=max_block &&
                      stored<=directory_end_-directory_-relative,"invalid group table entry");
                relative+=stored;
            }
            check(relative==directory_end_-directory_,"group table extent mismatch");
        }
        for(std::size_t i=0;i<page_count_;++i) {
            auto entry=directory_entry(i);
            if(!group_width_)check(EVP_DigestUpdate(ctx.get(),entry.data(),entry.size())==1,"directory hash failed");
            auto pos=le(entry,0,8),first=le(entry,8,8),stored=le(entry,16,4),raw=le(entry,20,4);
            check(pos==next && stored>0 && stored<=raw && raw<=max_block && next<=directory_ &&
                  stored<=directory_-next && first>previous && first<manifest_offset_ &&
                  (i || first==8),"invalid page directory entry");
            next+=stored;previous=first;
        }
        check(EVP_DigestFinal_ex(ctx.get(),bytes.data(),&len)==1 && len==32,"directory hash failed");
        for(auto b:bytes){hex+=alphabet[b>>4];hex+=alphabet[b&15];}
        check(next==directory_ && hex==digest.text,"directory hash or extent mismatch");
        }
        if(revision_>=6){
            section_count_=unsigned_number(root.at("section_count"));
            auto section_rows=unsigned_number(root.at("section_rows"));
            section_start_=directory_end;
            section_directory_=unsigned_number(root.at("section_directory"));
            check(section_count_<=(U(1)<<32) && section_rows>=1 && section_rows<=4096 &&
                  section_start_<=section_directory_ && section_directory_<=root_pos,"invalid section bounds");
            section_rows_=static_cast<std::size_t>(section_rows);
            section_pages_=section_count_/section_rows_+(section_count_%section_rows_!=0);
            check((root_pos-section_directory_)%48==0 &&
                  (root_pos-section_directory_)/48==section_pages_,"invalid section directory extent");
            const auto& expected=root.at("section_directory_sha256");
            check(expected.type==Node::String && expected.text.size()==64,"invalid section directory hash");
            if(!trusted_directory_){
            check(EVP_DigestInit_ex(ctx.get(),EVP_sha256(),nullptr)==1,"section directory hash init failed");
            seek(file_,section_directory_);next=section_start_;
            for(U i=0;i<section_pages_;++i){
                auto entry=read(file_,48);
                check(EVP_DigestUpdate(ctx.get(),entry.data(),entry.size())==1,"section directory hash failed");
                auto pos=le(entry,0,8),stored=le(entry,8,4),raw=le(entry,12,4);
                check(pos==next && stored>0 && stored<=raw && raw<=max_block &&
                      next<=section_directory_ && stored<=section_directory_-next,"invalid section directory entry");
                next+=stored;
            }
            check(EVP_DigestFinal_ex(ctx.get(),bytes.data(),&len)==1 && len==32,"section directory hash failed");
            hex.clear();for(auto b:bytes){hex+=alphabet[b>>4];hex+=alphabet[b&15];}
            check(next==section_directory_ && hex==expected.text,"section directory hash or extent mismatch");
            }
        }
    } else {
    const auto& blocks=root.at("blocks");
    check(blocks.type==Node::Array,"invalid block directory");
    U previous=7;
    for(const auto& item:blocks.array) {
        auto offset=unsigned_number(item);
        check(offset>previous && offset<manifest_offset_,"invalid block offset");
        offsets_.push_back(offset); previous=offset;
    }
    check((offsets_.empty()?manifest_offset_:offsets_.front())==8,"invalid first block offset");
    if(revision_==2) {
        const auto& index=root.at("temporal");
        check(index.type==Node::Array && index.array.size()==offsets_.size(),"invalid temporal index length");
        temporal_.reserve(index.array.size());
        for(const auto& item:index.array) {
            check(item.type==Node::Array && item.array.size()==3,"invalid temporal entry");
            std::array<std::string,3> row;
            for(unsigned i=0;i<3;++i) {
                check(item.array[i].type==Node::String && !item.array[i].text.empty() &&
                      item.array[i].text.size()<=max_note,"invalid temporal number");
                row[i]=item.array[i].text;
            }
            temporal_.push_back(std::move(row));
        }
    }
    }
    const auto& sections=root.at("chart").at("song").at("notes");
    check(sections.type==Node::Array && (revision_<6 || sections.array.empty()),"invalid chart sections");
    for(const auto& section:sections.array) {
        check(section.type==Node::Object,"invalid section");
        auto it=section.object.find("sectionNotes");
        bool present=it!=section.object.end();
        check(!present || (it->second.type==Node::Array && it->second.array.empty()),"invalid section skeleton");
        section_notes_.push_back(present);
    }
}
void Reader::load_section_page(U page) {
    check(revision_>=6 && page<section_pages_,"section page index out of range");
    if(page==cached_section_page_)return;
    seek(file_,section_directory_+page*48);auto entry=read(file_,48);
    auto pos=le(entry,0,8),stored=le(entry,8,4),raw=le(entry,12,4);
    check(pos>=section_start_ && pos<=section_directory_ &&
          stored>0 && stored<=raw && raw<=max_block && stored<=section_directory_-pos,
          "invalid section page entry");
    seek(file_,pos);auto payload=read(file_,static_cast<std::size_t>(stored));
    hash(payload,V(entry).substr(16,32));
    auto data=stored==raw?std::move(payload):decode_block(1,payload,static_cast<std::size_t>(raw));
    auto root=parse(data,limits::manifest_nodes());
    auto count=std::min<U>(section_rows_,section_count_-page*section_rows_);
    check(root.type==Node::Array && root.array.size()==count,"invalid section page count");
    std::vector<bool> notes;notes.reserve(static_cast<std::size_t>(count));
    for(const auto& section:root.array){
        check(section.type==Node::Object,"invalid section page skeleton");
        auto it=section.object.find("sectionNotes");bool present=it!=section.object.end();
        check(!present || (it->second.type==Node::Array && it->second.array.empty()),"invalid section page notes");
        notes.push_back(present);
    }
    section_page_json_=std::move(data);section_page_notes_=std::move(notes);cached_section_page_=page;
}
bool Reader::section_has_notes(U index){
    check(index<sections(),"section index out of range");
    if(revision_<6)return section_notes_[static_cast<std::size_t>(index)];
    load_section_page(index/section_rows_);
    return section_page_notes_[static_cast<std::size_t>(index%section_rows_)];
}
std::string Reader::section_page_json(U page){
    load_section_page(page);return section_page_json_;
}
std::string Reader::chart_json() const {
    return LexicalParser(manifest_,limits::manifest_nodes()).member("chart");
}
Reader::StoredSectionPage Reader::stored_section_page(U page){
    check(revision_>=6 && page<section_pages_,"section page index out of range");
    load_section_page(page);
    seek(file_,section_directory_+page*48);auto entry=read(file_,48);
    auto pos=le(entry,0,8),stored=le(entry,8,4),raw=le(entry,12,4);
    check(pos>=section_start_ && pos<=section_directory_ && stored>0 &&
          stored<=raw && raw<=max_block && stored<=section_directory_-pos,"invalid stored section page");
    seek(file_,pos);auto payload=read(file_,static_cast<std::size_t>(stored));
    hash(payload,V(entry).substr(16,32));
    return {std::move(payload),static_cast<std::size_t>(raw)};
}
std::string Reader::physical_block_bytes(std::size_t index){
    check(index<blocks(),"invalid physical block index");
    auto start=block_offset(index),end=index+1<blocks()?block_offset(index+1):manifest_offset_;
    check(end>=start && end-start>=(revision_>=4?36u:53u) &&
          end-start<=max_block+(revision_>=4?41u:52u),"invalid physical block extent");
    seek(file_,start);return read(file_,static_cast<std::size_t>(end-start));
}
std::string Reader::compact_block_bytes(std::size_t index){
    check(revision_>=4,"not a compact block archive");return physical_block_bytes(index);
}
void Reader::validate_sections(){
    // Unused sections must also be validated by full verification.
    for(U i=0;i<section_pages_;++i)load_section_page(i);
}
void Reader::load_group(std::size_t group){
    check(group_width_ && group<group_count_,"group index out of range");
    if(group==cached_group_)return;
    seek(file_,directory_+U(group)*48);auto entry=read(file_,48);
    auto pos=le(entry,0,8),stored=le(entry,8,4),raw=le(entry,12,4);
    check(pos>=U(group_count_)*48 && pos<=directory_end_-directory_ && stored>0 && stored<=raw && raw<=max_block &&
          stored<=directory_end_-directory_-pos && (group || pos==U(group_count_)*48),"invalid group extent");
    U next=directory_end_-directory_;
    if(group+1<group_count_)next=le(read(file_,8),0,8);
    check(pos+stored==next,"invalid next group extent");
    seek(file_,directory_+pos);auto payload=read(file_,static_cast<std::size_t>(stored));
    hash(payload,V(entry).substr(16,32));
    auto data=stored==raw?std::move(payload):decode_block(1,payload,static_cast<std::size_t>(raw));
    std::size_t p=0;auto var=[&](){
        U value=0;
        for(unsigned j=0;j<10;++j){
            check(p<data.size(),"truncated group integer");auto b=static_cast<unsigned char>(data[p++]);
            check(j<9 || b<=1,"group integer overflow");value|=U(b&127)<<(7*j);
            if(b<128){check(!j || b,"noncanonical group integer");return value;}
        }
        throw std::runtime_error("unterminated group integer");
    };
    U offset=var(),first=0;std::vector<std::string> rows;
    auto count=std::min(group_width_,page_count_-group*group_width_);
    auto put=[](std::string& out,U value,unsigned n){for(unsigned j=0;j<n;++j)out.push_back(char((value>>(8*j))&255));};
    for(std::size_t j=0;j<count;++j){
        auto delta=var(),size=var(),extra=var();
        check(delta && delta<=std::numeric_limits<U>::max()-first && size && size<=max_block &&
              extra<=max_block-size && size<std::numeric_limits<U>::max()-offset && data.size()-p>=32,"invalid grouped page entry");
        first+=delta;std::string row;put(row,offset,8);put(row,first,8);put(row,size,4);put(row,size+extra,4);
        row.append(data,p,32);p+=32;rows.push_back(std::move(row));offset+=size;
    }
    check(p==data.size(),"trailing group bytes");group_cache_=std::move(rows);cached_group_=group;
}
std::string Reader::directory_entry(std::size_t page){
    check(page<page_count_,"page index out of range");
    if(group_width_){load_group(page/group_width_);return group_cache_[page%group_width_];}
    seek(file_,directory_+U(page)*56);return read(file_,56);
}
void Reader::load_page(std::size_t page) {
    check(revision_>=3 && page<page_count_,"page index out of range");
    if(page==cached_page_)return;
    auto entry=directory_entry(page);
    auto pos=le(entry,0,8),first=le(entry,8,8),stored=le(entry,16,4),raw=le(entry,20,4);
    check(pos>=manifest_offset_ && pos<=directory_ && stored>0 && stored<=raw &&
          raw<=max_block && stored<=directory_-pos && first>=8 && first<manifest_offset_,"invalid page entry");
    U ceiling=manifest_offset_;
    if(page+1<page_count_) {
        auto next=directory_entry(page+1);ceiling=le(next,8,8);
        check(ceiling>first && ceiling<manifest_offset_,"invalid next page offset");
    }
    check(page || first==8,"invalid first page block offset");
    seek(file_,pos);auto payload=read(file_,static_cast<std::size_t>(stored));
    hash(payload,V(entry).substr(24,32));
    auto data=stored==raw?std::move(payload):decode_block(1,payload,static_cast<std::size_t>(raw));
    auto count=std::min(page_rows_,paged_blocks_-page*page_rows_);
    std::vector<PageRow> result(count);
    if(V(data).substr(0,4)=="PGD1") {
        std::size_t p=4;
        auto var=[&]() {
            U x=0;
            for(unsigned i=0;i<10;++i) {
                check(p<data.size(),"truncated page integer");
                auto b=static_cast<unsigned char>(data[p++]);
                check(i<9 || b<=1,"page integer overflow");
                x|=U(b&127)<<(7*i);
                if(b<128){check(!i || b,"noncanonical page integer");return x;}
            }
            throw std::runtime_error("unterminated page integer");
        };
        result[0].offset=first;
        for(std::size_t i=1;i<count;++i) {
            auto gap=var(),previous=result[i-1].offset;
            check(gap && gap<=std::numeric_limits<U>::max()-previous,"invalid page gap");
            result[i].offset=previous+gap;
        }
        if(paged_indexed_)for(unsigned c=0;c<3;++c)for(auto& row:result) {
            auto n=var();check(n>0 && n<=max_note && n<=data.size()-p,"invalid compact bound");
            row.bounds[c]=data.substr(p,static_cast<std::size_t>(n));p+=static_cast<std::size_t>(n);
        }
        check(p==data.size(),"trailing compact page bytes");
    } else {
        auto root=parse(data,1+count*6);
        check(root.type==Node::Array && root.array.size()==count,"invalid page row count");
        for(std::size_t i=0;i<count;++i) {
            const auto& row=root.array[i];
            check(row.type==Node::Array && row.array.size()==(paged_indexed_?2u:1u),"invalid page row");
            result[i].offset=unsigned_number(row.array[0]);
            if(paged_indexed_) {
                const auto& b=row.array[1];
                check(b.type==Node::Array && b.array.size()==3,"invalid page bounds");
                for(unsigned j=0;j<3;++j) {
                    check(b.array[j].type==Node::String,"invalid bound type");
                    result[i].bounds[j]=b.array[j].text;
                }
            }
        }
    }
    U previous=first-1;
    for(const auto& row:result) {
        check(row.offset>previous && row.offset<ceiling,"invalid page block offset");
        if(paged_indexed_)validate_temporal_bounds(row.bounds);
        previous=row.offset;
    }
    check(result.front().offset==first,"page first block mismatch");
    page_cache_=std::move(result);cached_page_=page;
}
U Reader::block_offset(std::size_t i) {
    check(i<blocks(),"block index out of range");
    if(revision_<3)return offsets_[i];
    load_page(i/page_rows_);return page_cache_[i%page_rows_].offset;
}
std::array<std::string,3> Reader::block_bounds(std::size_t i) {
    check(indexed() && i<blocks(),"no bounds for block");
    if(revision_==2)return temporal_[i];
    load_page(i/page_rows_);return page_cache_[i%page_rows_].bounds;
}
Reader::BlockHeader Reader::block_header(std::size_t index,U budget) {
    check(index<blocks(),"block index out of range");
    U start=block_offset(index), end=index+1<blocks()?block_offset(index+1):manifest_offset_;
    check(end>=start && end-start>=(revision_>=4?36u:53u),"truncated block");
    seek(file_,start);
    U count=0,raw=0,stored=0;
    unsigned codec=0;std::string checksum;
    if(revision_>=4){
        U consumed=0;
        auto byte=[&](){check(consumed<end-start-32,"truncated compact block integer");
            ++consumed;return unsigned(static_cast<unsigned char>(read(file_,1)[0]));};
        auto var=[&](){U n=0;for(unsigned i=0;i<4;++i){
            auto b=byte();n|=U(b&127)<<(7*i);
            if(b<128){check(!i || b,"noncanonical compact block integer");return n;}}
            throw std::runtime_error("oversized compact block integer");};
        codec=byte();count=var();raw=var();checksum=read(file_,32);stored=end-start-consumed-32;
    }else{
        auto header=read(file_,52);V h(header);
        check(h.substr(0,4)=="BLK1" && h.substr(5,3)==V("\0\0\0",3),"invalid block header");
        codec=static_cast<unsigned char>(h[4]);count=le(h,8,4);raw=le(h,12,4);stored=le(h,16,4);
        checksum=h.substr(20,32);check(stored==end-start-52,"invalid block extent");
    }
    check(raw>0 && raw<=max_block && stored>0 && stored<=max_block &&
          count>0 && count<=raw/8 && count<=budget,"invalid block sizes or budget");
    check(codec!=27 || revision_==5 || revision_==7,"trained codec requires revision 5 or 7");
    return BlockHeader{codec,count,end-stored,static_cast<std::size_t>(raw),static_cast<std::size_t>(stored),std::move(checksum)};
}
Reader::Frame Reader::read_frame(std::size_t index,U budget) {
    auto h=block_header(index,budget);
    auto packed=read(file_,h.stored_size);
    return Frame{h.codec,h.count,h.raw_size,std::move(h.checksum),std::move(packed)};
}
U Reader::visit_block(std::size_t index,const NoteVisitor& visitor,U budget) {
    U previous=0;
    return visit_ordered_block(index,visitor,budget,previous);
}
U Reader::visit_ordered_block(std::size_t index,const NoteVisitor& visitor,U budget,U& previous_section) {
    auto frame=read_frame(index,budget);
    auto codec=frame.codec;auto count=frame.count;auto raw=frame.raw_size;
    auto& packed=frame.packed;auto& checksum=frame.checksum;
    // Cache only identical compressed bytes with the same codec and extent.
    // Keep a local owning reference so a reentrant visitor cannot invalidate data.
    auto bytes=decoded_window_;
    detail::DecodedShape shape;
    if(!bytes || codec!=decoded_codec_ || raw!=decoded_size_ || packed!=decoded_packed_){
        auto expanded=codec==27 ? decode_trained(packed,static_cast<std::size_t>(raw),models_)
            : detail::decode_for_reader(codec,packed,static_cast<std::size_t>(raw),shape);
        bytes=std::make_shared<const std::string>(std::move(expanded));
    }
    hash(*bytes,checksum);
    decoded_codec_=codec;decoded_size_=static_cast<std::size_t>(raw);
    decoded_packed_=std::move(packed);decoded_window_=bytes;
    if(shape.integer_rows){
        // The decoder consumed and framed each triple and checked the exact
        // output extent. Verify the cross-block constraints even if no
        // visitor needs a second pass over the already checked row bytes.
        check(shape.integer_rows==count && count<=budget && previous_section==0 && section_has_notes(0),
              "integer block count, section or ordering mismatch");
        if(!visitor && revision_<=2)return count;
    }
    V data(*bytes); std::size_t pos=0; U found=0,previous=previous_section;
    // Views stay local to this immutable block. A dictionary row can
    // reuse a successful JSON check only on an exact byte match.
    std::array<V,16> checked{};
    while(pos<data.size()) {
        check(data.size()-pos>=8,"truncated note record");
        U section=le(data,pos,4), n=le(data,pos+4,4); pos+=8;
        // The same check covers transitions both within and between blocks.
        check(section>=previous && n>0 && n<=max_note && n<=data.size()-pos,"invalid note record");
        if(!found || section!=previous)check(section_has_notes(section),"invalid note section");
        check(++found<=count && found<=budget,"actual note count exceeds declaration");
        auto note=data.substr(pos,static_cast<std::size_t>(n)); pos+=static_cast<std::size_t>(n);
        if(codec==35){
            auto& prior=checked[n%checked.size()];
            // Framing above rejects n==0. Keep empty slots explicit here too.
            if(prior.empty() || prior!=note){validate_note_json(note);prior=note;}
        }else if(!shape.generated_json)validate_note_json(note);
        if(visitor) visitor(NoteRecord{static_cast<std::uint32_t>(section),note});
        previous=section;
    }
    check(found==count,"actual block count differs from declaration");
    if(revision_>=3 && indexed())compare_temporal_bounds(block_bounds(index),temporal_bounds(*bytes));
    previous_section=previous;
    return found;
}
Reader::ValidatedBlock Reader::validated_block(std::size_t index,U budget) {
    U previous=0;
    return validated_block_in_order(index,budget,previous);
}
Reader::ValidatedBlock Reader::validated_block_in_order(std::size_t index,U budget,U& previous) {
    // With no visitor the decode window cannot be replaced by re-entry.
    // Return its owning reference only after all frame and record checks.
    auto count=visit_ordered_block(index,{},budget,previous);
    return {decoded_window_,count};
}
U Reader::visit_all(const NoteVisitor& visitor,U budget) {
    check(!trusted_directory_,"full validation requires authenticated directories");
    check(total_<=budget,"declared note count exceeds budget");
    validate_sections();
    // Frame and row counts must both fit the remaining global total.
    // Forward the caller's visitor directly, including an empty visitor.
    U count=0,previous=0;
    for(std::size_t i=0;i<blocks();++i)
        count+=visit_ordered_block(i,visitor,total_-count,previous);
    check(count==total_,"actual global count differs from declaration"); return count;
}
U Reader::visit_all_parallel(const NoteVisitor& visitor,U budget,unsigned workers,std::size_t byte_budget) {
    check(!trusted_directory_,"full validation requires authenticated directories");
    check(workers>=1 && workers<=4,"validation workers must be 1..4");
    check(byte_budget>=2*max_block && byte_budget<=256u*1024u*1024u,
          "validation buffer budget must be 16..256 MiB");
    check(total_<=budget,"declared note count exceeds budget");
    validate_sections();
    struct Decoded {std::string bytes;U count;};
    struct Pending {std::size_t charge;std::future<Decoded> task;};
    std::deque<Pending> pending;
    std::size_t inflight=0;
    U scheduled=0,seen=0,previous=0;
    bool first=true;
    // Only the caller thread touches the archive stream, directories, section
    // caches, global count/order and visitor. Workers receive owned frame bytes.
    auto drain=[&](){
        auto result=pending.front().task.get();
        inflight-=pending.front().charge;pending.pop_front();
        V raw(result.bytes);std::size_t pos=0;U count=0;
        while(pos<raw.size()){
            // Worker already checked complete local framing. Still check
            // membership, global order, and budget for every physical record.
            auto section=le(raw,pos,4),n=le(raw,pos+4,4);pos+=8;
            check(n>0 && n<=max_note && n<=raw.size()-pos,"invalid parallel record extent");
            check(section<sections() && section_has_notes(section) &&
                  (first || section>=previous) && seen<total_ && seen<budget,
                  "global note count, section or ordering mismatch");
            ++seen;++count;first=false;previous=section;
            auto note=raw.substr(pos,static_cast<std::size_t>(n));pos+=static_cast<std::size_t>(n);
            if(visitor)visitor(NoteRecord{static_cast<std::uint32_t>(section),note});
        }
        check(count==result.count,"parallel result count mismatch");
    };
    for(std::size_t i=0;i<blocks();++i){
        // Reserve worst-case space before reading another frame, so the input
        // being read is covered by the same queue buffer budget.
        while(!pending.empty() && (pending.size()>=workers || inflight>byte_budget-2*max_block))drain();
        auto frame=read_frame(i,total_-scheduled);
        scheduled+=frame.count;
        auto charge=frame.raw_size+frame.packed.size();
        check(charge<=byte_budget-inflight,"validation buffer budget exceeded");
        bool has_bounds=indexed();
        auto bounds=has_bounds?block_bounds(i):std::array<std::string,3>{};
        auto task=std::async(std::launch::async,[frame=std::move(frame),has_bounds,bounds=std::move(bounds),this]() mutable -> Decoded {
            auto bytes=frame.codec==27?decode_trained(frame.packed,frame.raw_size,models_):
                decode_block(frame.codec,frame.packed,frame.raw_size);
            hash(bytes,frame.checksum);
            V raw(bytes);std::size_t pos=0;U count=0,previous=0;
            while(pos<raw.size()){
                check(raw.size()-pos>=8,"truncated parallel record");
                auto section=le(raw,pos,4),n=le(raw,pos+4,4);pos+=8;
                check(n>0 && n<=max_note && n<=raw.size()-pos &&
                      (!count || section>=previous) && count<frame.count,"invalid parallel record");
                validate_note_json(raw.substr(pos,static_cast<std::size_t>(n)));
                pos+=static_cast<std::size_t>(n);++count;previous=section;
            }
            check(count==frame.count,"parallel block count mismatch");
            if(has_bounds)compare_temporal_bounds(bounds,temporal_bounds(bytes));
            return Decoded{std::move(bytes),count};
        });
        inflight+=charge;pending.push_back(Pending{charge,std::move(task)});
    }
    while(!pending.empty())drain();
    check(scheduled==total_ && seen==total_,"actual global count differs from declaration");
    return seen;
}
}
