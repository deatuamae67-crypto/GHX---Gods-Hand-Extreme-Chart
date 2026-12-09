#include "ghx/reader.hpp"
#include "ghx/temporal.hpp"
#include <charconv>
#include <iostream>
#include <limits>
#include <stdexcept>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#include <cstdio>
#endif

namespace {
std::uint64_t number(std::string_view text) {
    std::uint64_t n=0;
    auto r=std::from_chars(text.data(),text.data()+text.size(),n);
    if(r.ec!=std::errc{} || r.ptr!=text.data()+text.size())
        throw std::runtime_error("expected unsigned integer");
    return n;
}
void u32(std::uint32_t n) {
    for(unsigned i=0;i<4;++i) std::cout.put(char((n>>(8*i))&255));
}
void binary_stdout() {
#ifdef _WIN32
    if(_setmode(_fileno(stdout),_O_BINARY)==-1)
        throw std::runtime_error("could not enable binary stdout");
#endif
}
void record(const ghx::NoteRecord& note) {
    u32(note.section);
    u32(static_cast<std::uint32_t>(note.json.size()));
    std::cout.write(note.json.data(),static_cast<std::streamsize>(note.json.size()));
    if(!std::cout) throw std::runtime_error("output failed");
}
void usage() {
    std::cerr << "Usage: ghx-native validate|records|inspect chart.ghx [--max-notes N]\n"
              << "       ghx-native block chart.ghx INDEX [--max-notes N]\n"
              << "       ghx-native range chart.ghx BEGIN END [--max-notes N]\n"
              << "records/block/range write binary records to stdout; discard output on any error.\n";
}
}
int main(int argc,char** argv) {
    try {
        if(argc<3) { usage(); return 2; }
        std::string_view command=argv[1];
        if(command!="validate" && command!="records" && command!="inspect" && command!="block" && command!="range") {
            usage(); return 2;
        }
        int next=3; std::uint64_t index=0,limit=ghx::default_note_budget;
        if(command=="block") {
            if(argc<=next) throw std::runtime_error("missing block index");
            index=number(argv[next++]);
        }
        std::string_view begin,end;
        if(command=="range") {
            if(argc<next+2) throw std::runtime_error("missing interval bounds");
            begin=argv[next++]; end=argv[next++];
        }
        if(argc!=next) {
            if(argc!=next+2 || std::string_view(argv[next])!="--max-notes")
                throw std::runtime_error("invalid arguments");
            limit=number(argv[next+1]);
        }
        if(command=="range") {
            ghx::StreamingOptions options; options.max_notes=limit;
            ghx::TemporalReader reader(argv[2],options);
            binary_stdout(); reader.query(begin,end,record,limit);
            std::cout.flush();
            if(!std::cout) throw std::runtime_error("output failed");
            return 0;
        }
        ghx::Reader reader(argv[2]);
        if(command=="inspect") {
            std::cout << "{\"declared_notes\":" << reader.declared_notes()
                      << ",\"blocks\":" << reader.blocks()
                      << ",\"records_verified\":false}\n";
        } else if(command=="validate") {
            auto n=reader.visit_all({},limit);
            std::cout << "{\"actual_notes\":" << n << ",\"valid\":true}\n";
        } else {
            binary_stdout();
            if(command=="records") reader.visit_all(record,limit);
            else {
                if(index>std::numeric_limits<std::size_t>::max())
                    throw std::runtime_error("block index exceeds native range");
                reader.visit_block(static_cast<std::size_t>(index),record,limit);
            }
            std::cout.flush();
            if(!std::cout) throw std::runtime_error("output failed");
        }
        return 0;
    } catch(const std::exception& e) {
        std::cerr << "GHX: " << e.what() << '\n'; return 1;
    }
}
