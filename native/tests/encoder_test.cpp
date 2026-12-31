#include "ghx/encoder.hpp"
#include "../src/automatic.hpp"
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>
#include <limits>
#include <cstdint>
#include <array>
#include <string>
int main(int argc,char** argv) {
    try {
        if(argc==4 && std::string(argv[1])=="--decode-batch"){
            // Input u32 count then u8 codec,u32 expected,u32 stored,payload.
            // Output u8 accepted,u32 result length,exact bytes for success.
            std::ifstream in(argv[2],std::ios::binary);
            std::ofstream out(argv[3],std::ios::binary|std::ios::trunc);
            if(!in || !out)throw std::runtime_error("batch fixture open failed");
            auto u32=[&](){
                std::array<unsigned char,4> b{};
                if(!in.read(reinterpret_cast<char*>(b.data()),4))throw std::runtime_error("truncated batch");
                std::uint32_t n=0;for(unsigned i=0;i<4;++i)n|=std::uint32_t(b[i])<<(8*i);return n;
            };
            auto put=[&](std::uint32_t n){for(unsigned i=0;i<4;++i)out.put(char((n>>(8*i))&255));};
            auto count=u32();if(count>100000)throw std::runtime_error("batch case budget exceeded");
            ghx::ModelBank bank{};for(auto& row:bank)row.fill(16);
            for(std::uint32_t i=0;i<count;++i){
                auto codec=in.get();if(codec==EOF)throw std::runtime_error("truncated batch codec");
                auto expected=u32(),stored=u32();
                if(stored>(8u<<20))throw std::runtime_error("batch input budget exceeded");
                std::string data(stored,'\0');
                if(!in.read(data.data(),static_cast<std::streamsize>(stored)))throw std::runtime_error("truncated batch payload");
                bool accepted=false;std::string decoded;
                try{
                    decoded=codec==27?ghx::decode_trained(data,expected,bank):ghx::decode_block(static_cast<unsigned>(codec),data,expected);
                    accepted=true;
                }catch(const std::runtime_error&){}
                if(accepted && decoded.size()!=expected)throw std::runtime_error("batch decoded extent mismatch");
                out.put(accepted?1:0);put(accepted?static_cast<std::uint32_t>(decoded.size()):0);
                if(accepted)out.write(decoded.data(),static_cast<std::streamsize>(decoded.size()));
                if(!out)throw std::runtime_error("batch output failed");
            }
            if(in.peek()!=EOF)throw std::runtime_error("trailing batch input");
            out.close();if(!out)throw std::runtime_error("batch close failed");
            return 0;
        }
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
        if(argc==5 && std::string(argv[1])=="--absolute-compare"){
            std::ifstream in(argv[2],std::ios::binary);
            if(!in)throw std::runtime_error("cannot open absolute fixture");
            std::string raw((std::istreambuf_iterator<char>(in)),{});
            auto write=[](const char* path,const ghx::EncodedBlock& block){
                std::ofstream out(path,std::ios::binary);out.put(static_cast<char>(block.codec));
                out.write(block.payload.data(),static_cast<std::streamsize>(block.payload.size()));
                out.close();if(!out)throw std::runtime_error("absolute output write failed");
            };
            auto previous=ghx::encode_block_baseline(raw,ghx::CompressionProfile::absolute);
            auto tuned=ghx::encode_block(raw,ghx::CompressionProfile::absolute);
            if(tuned.payload.size()>previous.payload.size())throw std::runtime_error("absolute regression");
            write(argv[3],previous);write(argv[4],tuned);return 0;
        }
        if(argc==3 && std::string(argv[1])=="--automatic-sizes"){
            std::ifstream in(argv[2],std::ios::binary);
            if(!in)throw std::runtime_error("cannot open automatic fixture");
            std::string raw(std::istreambuf_iterator<char>(in),{}),prior;
            auto block=ghx::detail::automatic_block(raw,&prior);
            std::cout<<block.codec<<" "<<block.payload.size()<<" "<<prior.size()<<"\n";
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
