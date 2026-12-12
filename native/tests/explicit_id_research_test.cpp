#include "ghx/explicit_id_research.hpp"
#include "ghx/codec.hpp"
#include <fstream>
#include <iostream>
#include <limits>
#include <stdexcept>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

namespace {
std::string read(const char* path,std::size_t limit){
    std::ifstream in(path,std::ios::binary|std::ios::ate);
    if(!in)throw std::runtime_error("cannot open fixture");
    auto n=in.tellg();
    if(n<=0||n>static_cast<std::streamoff>(limit))throw std::runtime_error("fixture extent");
    std::string s(static_cast<std::size_t>(n),'\0');in.seekg(0);
    if(!in.read(s.data(),static_cast<std::streamsize>(s.size())))throw std::runtime_error("short fixture");
    return s;
}
std::uint64_t number64(const char* text){
    std::string s(text);std::size_t end=0;
    if(s.empty()||s.find_first_not_of("0123456789")!=std::string::npos)throw std::runtime_error("invalid integer");
    auto n=std::stoull(s,&end);
    if(end!=s.size())throw std::runtime_error("integer bounds");
    return static_cast<std::uint64_t>(n);
}
std::size_t number(const char* text){
    auto n=number64(text);
    if(n>std::numeric_limits<std::size_t>::max())throw std::runtime_error("size bounds");
    return static_cast<std::size_t>(n);
}
void write32(std::uint32_t n){for(unsigned i=0;i<4;++i)std::cout.put(char((n>>(8*i))&255));}
}
int main(int argc,char** argv){
    try{
        if(argc!=4&&argc!=6)throw std::runtime_error("usage: PAYLOAD RAW_SIZE DIGEST [OFFSET LENGTH]; ordinals on stdin");
        auto view=argc==6?std::make_unique<ghx::research::ExplicitIdView>(std::filesystem::path(argv[1]),number64(argv[4]),number(argv[5]),number(argv[2])):
            std::make_unique<ghx::research::ExplicitIdView>(read(argv[1],ghx::max_block),number(argv[2]));
        bool rejected=false;
        try{(void)view->record_at(0);}catch(const std::runtime_error&){rejected=true;}
        if(!rejected)throw std::runtime_error("unverified lookup accepted");
        std::size_t visited=0;
        view->verify(read(argv[3],32),[&](const ghx::research::ExplicitIdView::Record& record){
            if(record.note.empty())throw std::runtime_error("empty visitor record");
            ++visited;
        });
        if(visited!=view->rows())throw std::runtime_error("visitor count");
#ifdef _WIN32
        if(_setmode(_fileno(stdout),_O_BINARY)==-1)throw std::runtime_error("binary stdout");
#endif
        std::string token;
        while(std::cin>>token){auto record=view->record_at(number(token.c_str()));write32(record.section);write32(static_cast<std::uint32_t>(record.note.size()));std::cout.write(record.note.data(),static_cast<std::streamsize>(record.note.size()));}
        std::cout.flush();if(!std::cout)throw std::runtime_error("output failure");
        return 0;
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
