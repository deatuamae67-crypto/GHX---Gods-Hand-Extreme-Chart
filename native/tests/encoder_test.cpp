#include "ghx/encoder.hpp"
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>
#include <limits>
int main(int argc,char** argv) {
    try {
        if(argc==2 && std::string(argv[1])=="--training-overflow"){
            ghx::TrainingHistogram h{};
            h[0][0]=std::numeric_limits<std::uint64_t>::max()-1;
            h[0][1]=1;
            auto m=ghx::normalize_training(h);
            if(m[0][0]!=3841 || m[0][1]!=1 || m[1][0]!=16)
                throw std::runtime_error("normalization at uint64 limit failed");
            h[0][1]=2;
            bool rejected=false;
            try{ghx::normalize_training(h);}catch(const std::runtime_error&){rejected=true;}
            if(!rejected)throw std::runtime_error("overflow not rejected");
            return 0;
        }
        if(argc==4 && std::string(argv[1])=="--trained"){
            std::ifstream in(argv[2],std::ios::binary);
            if(!in)throw std::runtime_error("cannot open training fixture");
            std::string raw((std::istreambuf_iterator<char>(in)),{});
            ghx::TrainingHistogram h{};
            if(!ghx::accumulate_training(h,raw))throw std::runtime_error("no training transform");
            auto models=ghx::normalize_training(h);
            auto payload=ghx::encode_trained(raw,models);
            if(payload.empty() || ghx::decode_trained(payload,raw.size(),models)!=raw)
                throw std::runtime_error("trained codec mismatch");
            std::ofstream out(argv[3],std::ios::binary);
            for(const auto& row:models)for(auto f:row){
                out.put(char(f&255));out.put(char(f>>8));
            }
            out.write(payload.data(),static_cast<std::streamsize>(payload.size()));
            out.close();if(!out)throw std::runtime_error("training fixture write failed");
            return 0;
        }
        if(argc==5 && std::string(argv[1])=="--encode"){
            std::ifstream in(argv[3],std::ios::binary);
            if(!in)throw std::runtime_error("cannot open raw fixture");
            std::string raw((std::istreambuf_iterator<char>(in)),{});
            auto codec=static_cast<unsigned>(std::stoul(argv[2]));
            auto payload=ghx::encode_block_as(codec,raw);
            std::ofstream out(argv[4],std::ios::binary);
            out.write(payload.data(),static_cast<std::streamsize>(payload.size()));
            out.close();if(!out)throw std::runtime_error("forced encoding write failed");
            return 0;
        }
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
        for(unsigned id=0;id<27;++id) {
            auto packed=ghx::encode_block_as(id,raw);
            std::ofstream out(std::string(argv[2])+"/"+std::to_string(id)+".bin",std::ios::binary);
            out.write(packed.data(),static_cast<std::streamsize>(packed.size()));
            out.close();
            if(!out) throw std::runtime_error("cannot write encoded fixture");
        }
        return 0;
    } catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
