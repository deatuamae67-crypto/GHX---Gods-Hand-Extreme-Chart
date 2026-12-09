// Input selector: 0 ordinary GHX, 1 GHXH, 2 u32 archive length + GHX/GHXI pair.
// 3 ordinary GHX with recomputed root checksum when its footer is plausible.
// The harness writes only small temporary synthetic inputs; no extraction.
#include "ghx/reader.hpp"
#include "ghx/temporal.hpp"
#include <openssl/sha.h>
#include <filesystem>
#include <fstream>
#include <random>
#include <stdexcept>
#include <string>
#include <string_view>
#include <cstdint>
#include <cstdlib>
namespace {
struct Temp {
    std::filesystem::path dir;
    Temp(){
        std::random_device rng;
        for(int i=0;i<32;++i){
            auto p=std::filesystem::temp_directory_path()/("ghx-fuzz-"+std::to_string(rng())+"-"+std::to_string(rng()));
            if(std::filesystem::create_directory(p)){dir=p;return;}
        }
        throw std::runtime_error("fuzz temp unavailable");
    }
    ~Temp(){std::error_code e;std::filesystem::remove_all(dir,e);}
};
void put(const std::filesystem::path& path,std::string_view data){
    std::ofstream out(path,std::ios::binary|std::ios::trunc);
    out.write(data.data(),static_cast<std::streamsize>(data.size()));
    out.close();if(!out)std::abort();
}
std::uint64_t get(std::string_view data,std::size_t pos,unsigned n){
    std::uint64_t v=0;for(unsigned i=0;i<n;++i)v|=std::uint64_t(static_cast<unsigned char>(data[pos+i]))<<(8*i);return v;
}
void reseal(std::string& data){
    if(data.size()<60)return;
    const auto footer=data.size()-52;
    const auto start=get(data,footer+4,8),length=get(data,footer+12,8);
    if(start<8 || start>footer || !length || length!=footer-start)return;
    unsigned char hash[32];
    if(!SHA256(reinterpret_cast<const unsigned char*>(data.data()+start),static_cast<std::size_t>(length),hash))std::abort();
    data.replace(footer+20,32,reinterpret_cast<const char*>(hash),32);
}
}
extern "C" int LLVMFuzzerTestOneInput(const std::uint8_t* data,std::size_t size){
    if(size<2 || size>131072)return 0;
    static Temp temp;
    const auto archive=temp.dir/"a.ghx",index=temp.dir/"a.ghxi";
    const auto mode=data[0]%4;std::string_view bytes(reinterpret_cast<const char*>(data+1),size-1);
    // File creation failures must not be mistaken for parser rejection.
    if(mode==2){
        if(bytes.size()<5)return 0;
        auto n=get(bytes,0,4);bytes.remove_prefix(4);
        if(n<60 || n>=bytes.size())return 0;
        put(archive,bytes.substr(0,static_cast<std::size_t>(n)));put(index,bytes.substr(static_cast<std::size_t>(n)));
    }else if(mode==3){std::string copy(bytes);reseal(copy);put(archive,copy);}
    else put(archive,bytes);
    try{
        constexpr std::uint64_t budget=4096;
        if(mode==1)ghx::verify_embedded_hierarchy(archive,budget);
        else if(mode==2)ghx::verify_hierarchy(archive,index,budget);
        else{
            ghx::Reader reader(archive);
            if(reader.revision()==2){
                ghx::StreamingOptions opts;opts.max_notes=budget;opts.index_bytes=1u<<20;
                ghx::TemporalReader temporal(archive,opts);
                if(!temporal.fully_verified())std::abort();
            }else if(reader.visit_all({},budget)!=reader.declared_notes())std::abort();
        }
    }catch(const std::runtime_error&){}
    return 0;
}
