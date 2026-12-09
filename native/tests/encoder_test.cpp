#include "ghx/encoder.hpp"
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>
int main(int argc,char** argv) {
    try {
        if(argc==5 && std::string(argv[1])=="--decode") {
            std::ifstream packed_file(argv[3],std::ios::binary), raw_file(argv[4],std::ios::binary);
            if(!packed_file || !raw_file) throw std::runtime_error("cannot open decode fixture");
            std::string packed((std::istreambuf_iterator<char>(packed_file)),{});
            std::string raw((std::istreambuf_iterator<char>(raw_file)),{});
            auto codec=static_cast<unsigned>(std::stoul(argv[2]));
            if(ghx::decode_block(codec,packed,raw.size())!=raw)
                throw std::runtime_error("forced decoder byte mismatch");
            return 0;
        }
        if(argc!=3) throw std::runtime_error("expected raw fixture and output directory");
        std::ifstream in(argv[1],std::ios::binary);
        if(!in) throw std::runtime_error("cannot open raw fixture");
        std::string raw((std::istreambuf_iterator<char>(in)),{});
        for(unsigned id=0;id<21;++id) {
            auto packed=ghx::encode_block_as(id,raw);
            std::ofstream out(std::string(argv[2])+"/"+std::to_string(id)+".bin",std::ios::binary);
            out.write(packed.data(),static_cast<std::streamsize>(packed.size()));
            out.close();
            if(!out) throw std::runtime_error("cannot write encoded fixture");
        }
        return 0;
    } catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
