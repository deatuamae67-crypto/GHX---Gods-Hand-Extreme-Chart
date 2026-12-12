#include "ghx/compact_ordinal_trailer.hpp"
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>
#include <string>

int main(int argc,char** argv){
    try{
        if(argc!=4)throw std::runtime_error("usage: file|tail PATH SIZE");
        std::ifstream in(argv[2],std::ios::binary);
        if(!in)throw std::runtime_error("open");
        auto size=std::stoull(argv[3]);
        ghx::research::CompactOrdinalExtent extent{};
        if(std::string(argv[1])=="file")extent=ghx::research::read_compact_trailer(in,size);
        else if(std::string(argv[1])=="tail"){
            std::string tail((std::istreambuf_iterator<char>(in)),{});
            extent=ghx::research::parse_compact_trailer(tail,size);
        }else throw std::runtime_error("mode");
        std::cout<<extent.prefix<<' '<<extent.index<<' '<<extent.trailer<<'\n';
        return 0;
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
