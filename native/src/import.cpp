#include "ghx/writer.hpp"
#include "ghx/temporal.hpp"
#include <rapidjson/document.h>
#include <chrono>
#include <fstream>
#include <functional>
#include <random>
#include <set>
#include <stdexcept>
#include <system_error>

namespace ghx {
namespace {
using S=std::string;
using V=std::string_view;
using U=std::uint64_t;
constexpr std::size_t meta_limit=64u<<20;
void check(bool b,const char* msg) {if(!b) throw std::runtime_error(msg);}
void append(S& out,V value,std::size_t limit) {
    check(out.size()<=limit && value.size()<=limit-out.size(),"JSON value exceeds limit");out.append(value);
}
bool ws(int c) {return c==' ' || c=='\n' || c=='\r' || c=='\t';}
class Parser {
    std::istream& in;
    Writer& writer;
    int peek() {while(ws(in.peek())) in.get();return in.peek();}
    void expect(char c) {check(peek()==c,"unexpected JSON token");in.get();}
    void ch(S& out,char c,std::size_t limit) {check(out.size()<limit,"JSON value exceeds limit");out.push_back(c);}
    S string(std::size_t limit) {
        expect('"');S out="\"";bool escape=false;
        while(true) {
            int c=in.get();check(c!=EOF && c>=32,"invalid JSON string");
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
        if(peek()=='}') {in.get();return "{}";}
        while(true) {
            auto raw=string(limit);auto name=key_name(raw);
            check(keys.insert(name).second,"duplicate JSON key");
            expect(':');append(out,raw,limit);ch(out,':',limit);
            append(out,member(name),limit);
            if(peek()=='}') {in.get();ch(out,'}',limit);return out;}
            expect(',');ch(out,',',limit);
        }
    }
    S value(std::size_t limit,unsigned depth=0) {
        check(depth<128,"JSON depth exceeds limit");
        int c=peek();
        if(c=='"') return string(limit);
        if(c=='{') return object([&](const S&){return value(limit,depth+1);},limit);
        if(c=='[') {
            in.get();S out="[";
            if(peek()==']') {in.get();return "[]";}
            while(true) {
                append(out,value(limit,depth+1),limit);
                if(peek()==']') {in.get();ch(out,']',limit);return out;}
                expect(',');ch(out,',',limit);
            }
        }
        S out;
        while((c=in.peek())!=EOF && !ws(c) && c!=',' && c!=']' && c!='}') {
            ch(out,char(in.get()),limit);
        }
        check(!out.empty(),"expected JSON value");
        return out; // full native JSON validation rejects invalid literals
    }
    S notes(std::uint32_t section) {
        expect('[');
        if(peek()==']') {in.get();return "[]";}
        while(true) {
            writer.append(section,value(max_note));
            if(peek()==']') {in.get();return "[]";}
            expect(',');
        }
    }
    S sections() {
        expect('[');S out="[";U section=0;
        if(peek()==']') {in.get();return "[]";}
        while(true) {
            check(section<=0xffffffffu,"section index overflow");
            append(out,object([&](const S& key){
                return key=="sectionNotes"?notes(static_cast<std::uint32_t>(section)):value(meta_limit);
            },meta_limit),meta_limit);
            ++section;
            if(peek()==']') {in.get();ch(out,']',meta_limit);return out;}
            expect(',');ch(out,',',meta_limit);
        }
    }
public:
    Parser(std::istream& input,Writer& w):in(input),writer(w){}
    S parse() {
        bool song=false,found_notes=false;
        auto skeleton=object([&](const S& key) {
            if(key!="song") return value(meta_limit);
            song=true;
            return object([&](const S& field) {
                if(field!="notes") return value(meta_limit);
                found_notes=true;return sections();
            },meta_limit);
        },meta_limit);
        check(song && found_notes && peek()==EOF && in.eof() && !in.bad(),"invalid Psych chart or trailing data");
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
U pack_json(const std::filesystem::path& source,const std::filesystem::path& destination,WriterOptions options) {
    check(!std::filesystem::exists(destination),"destination already exists");
    std::ifstream in(source,std::ios::binary);check(bool(in),"cannot open source JSON");
    Temp temp(destination);auto candidate=temp.dir/"chart.ghx";
    U total;
    {
        std::ofstream out(candidate,std::ios::binary);check(bool(out),"cannot create temporary GHX");
        Writer writer(out,options);Parser parser(in,writer);
        auto skeleton=parser.parse();total=writer.finish(skeleton);
        out.close();check(bool(out),"could not close GHX");
    }
    // Verify all records before publication. Indexed files also verify bounds.
    if(options.indexed) {
        StreamingOptions o;o.max_notes=options.max_notes;
        TemporalReader reader(candidate,o);check(reader.fully_verified() && reader.notes()==total,"index verification failed");
    } else {
        Reader reader(candidate);check(reader.visit_all({},options.max_notes)==total,"verification failed");
    }
    // Atomic no-overwrite publication on the same filesystem. Hard links must
    // be supported by the destination filesystem; no unsafe overwrite fallback.
    std::filesystem::create_hard_link(candidate,destination);
    return total;
}
}
