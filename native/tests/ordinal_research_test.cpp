#include "ghx/ordinal_research.hpp"
#include <iostream>
#include <stdexcept>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif
namespace {
std::uint64_t number(const std::string& s){
    if(s.empty()||s.find_first_not_of("0123456789")!=std::string::npos)throw std::runtime_error("invalid ordinal");
    return std::stoull(s);
}
void write32(std::uint32_t n){for(unsigned j=0;j<4;++j)std::cout.put(char((n>>(8*j))&255));}
}
int main(int argc,char** argv){
    try{
        if(argc<3||argc>5)throw std::runtime_error("usage: GHXO BUDGET [AUTH_BYTES [LOOKUP_BYTES]]");
        ghx::research::OrdinalReader view(argv[1],number(argv[2]),argc>=4?number(argv[3]):64ull<<20,argc==5?number(argv[4]):0);
#ifdef _WIN32
        if(_setmode(_fileno(stdout),_O_BINARY)==-1)throw std::runtime_error("binary stdout");
#endif
        std::string token;
        while(std::cin>>token){
            auto i=number(token);auto loc=view.locate(i);
            if(loc.headers>4096||i<loc.first||i-loc.first>=loc.count)throw std::runtime_error("locator bound");
            view.visit(i,[](const ghx::NoteRecord& r){
                write32(r.section);write32(static_cast<std::uint32_t>(r.json.size()));
                std::cout.write(r.json.data(),static_cast<std::streamsize>(r.json.size()));
            });
        }
        std::cout.flush();if(!std::cout)throw std::runtime_error("output failure");
        if(argc==5)std::cerr<<"LOOKUP "<<(view.lookup()?view.lookup()->bytes():0)<<'\n';
        if(argc>=4){
            const auto stats=view.query_stats();
            std::cerr<<"AUTH "<<stats.table_bytes<<' '<<stats.authenticated_loads<<' '<<stats.replayed_loads<<'\n';
        }
        return 0;
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
