#include "ghx/binary_entropy_research.hpp"
#include "ghx/codec.hpp"
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>

namespace {
std::string read(const char* path){
    std::ifstream in(path,std::ios::binary|std::ios::ate);
    if(!in)throw std::runtime_error("cannot open fixture");
    auto n=in.tellg();
    if(n<=0||n>static_cast<std::streamoff>(ghx::max_block))throw std::runtime_error("fixture extent");
    std::string s(static_cast<std::size_t>(n),'\0');in.seekg(0);
    if(!in.read(s.data(),static_cast<std::streamsize>(s.size())))throw std::runtime_error("cannot read fixture");
    return s;
}
}
int main(int argc,char** argv){
    try{
        if(argc!=4)throw std::runtime_error("usage: --encode RAW PAYLOAD or --decode PAYLOAD RAW");
        std::string mode(argv[1]);
        if(mode=="--encode"){
            auto raw=read(argv[2]);auto payload=ghx::research::encode_binary_entropy(raw);
            if(payload.empty())throw std::runtime_error("ineligible binary alphabet");
            std::ofstream out(argv[3],std::ios::binary|std::ios::trunc);
            out.write(payload.data(),static_cast<std::streamsize>(payload.size()));
            out.close();if(!out)throw std::runtime_error("fixture write failed");
        }else if(mode=="--decode"){
            auto payload=read(argv[2]),raw=read(argv[3]);
            if(ghx::research::decode_binary_entropy(payload,raw.size())!=raw)throw std::runtime_error("decoded bytes differ");
        }else throw std::runtime_error("unknown mode");
        return 0;
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
