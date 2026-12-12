#include "ghx/compact_global_ordinal.hpp"
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif
using U=ghx::CompactGlobalOrdinal::U;
using Locator=ghx::CompactGlobalOrdinal::Locator;
U read64(std::istream& in){U v=0;for(unsigned i=0;i<8;++i){int b=in.get();if(b<0)throw std::runtime_error("short expected integer");v|=U(b)<<(8*i);}return v;}
std::string read_bytes(std::istream& in,std::size_t n){std::string s(n,'\0');in.read(s.data(),static_cast<std::streamsize>(n));if(!in)throw std::runtime_error("short binding");return s;}
void write64(U v){for(unsigned i=0;i<8;++i)std::cout.put(char((v>>(8*i))&255));}
int main(int argc,char** argv){
    try{
        if(argc!=5)throw std::runtime_error("usage: INDEX EXPECTED OFFSET LENGTH");
#ifdef _WIN32
        _setmode(_fileno(stdout),_O_BINARY);
#endif
        std::ifstream index(argv[1],std::ios::binary),expected(argv[2],std::ios::binary);
        if(!index || !expected)throw std::runtime_error("open");
        ghx::CompactGlobalOrdinal::Binding b{};b.total=read64(expected);b.blocks=read64(expected);b.source_size=read64(expected);b.source_hash=read_bytes(expected,32);b.record_hash=read_bytes(expected,32);
        ghx::CompactGlobalOrdinal view(index,std::stoull(argv[3]),std::stoull(argv[4]));
        bool rejected=false;try{view.locator(0);}catch(const std::exception&){rejected=true;}if(!rejected)throw std::runtime_error("unverified lookup accepted");
        view.verify(b,[&](Locator& p){if(expected.peek()==EOF)return false;p.first=read64(expected);p.second=read64(expected);return true;});
        U i;while(std::cin>>i){auto p=view.locator(i);write64(p.first);write64(p.second);}if(!std::cin.eof())throw std::runtime_error("invalid query");
        return 0;
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
