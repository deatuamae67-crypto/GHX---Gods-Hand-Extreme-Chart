#include "ghx/strict_envelope.hpp"
#include <iostream>
#include <cstdint>
#include <csignal>
#include <stdexcept>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif
int main(int argc,char** argv){
    try{
        if(argc!=3)throw std::runtime_error("syntax|metadata LIMIT or frame 0|1 or header 0");
#ifdef _WIN32
        if(_setmode(_fileno(stdin),_O_BINARY)==-1||_setmode(_fileno(stdout),_O_BINARY)==-1)
            {std::cerr<<"binary standard IO\n";return 2;}
#endif
#ifdef SIGPIPE
        if(std::signal(SIGPIPE,SIG_IGN)==SIG_ERR){
            std::cerr<<"cannot ignore SIGPIPE\n";return 2;
        }
#endif
        std::string mode(argv[1]),arg(argv[2]);
        if(arg.empty()||arg.find_first_not_of("0123456789")!=std::string::npos)throw std::runtime_error("invalid argument");
        // Parse within the actual test budget, rejecting before overflow.
        constexpr std::uint64_t budget=64ull<<20;
        std::uint64_t n=0;
        for(char c:arg){
            const auto digit=static_cast<unsigned>(c-'0');
            if(n>(budget-digit)/10)throw std::runtime_error("test budget");
            n=n*10+digit;
        }
        std::string wire;
        char buf[4096];
        while(std::cin.read(buf,sizeof buf)||std::cin.gcount()){
            if(wire.size()+std::size_t(std::cin.gcount())>(128u<<20))throw std::runtime_error("test input budget");
            wire.append(buf,std::size_t(std::cin.gcount()));
        }
        if(std::cin.bad()||!std::cin.eof()){
            std::cerr<<"input failure\n";return 2;
        }
        std::string out;
        if(mode=="syntax")out=ghx::research::expand_v10_syntax(wire,std::size_t(n));
        else if(mode=="metadata")out=ghx::research::expand_v10_metadata(wire,std::size_t(n));
        else if(mode=="header"&&n==0){
            auto h=ghx::research::parse_v10_transport_header(wire);
            out=std::to_string(h.stride)+","+std::to_string(h.outer_mode)+","+std::to_string(h.projection)+","+
                std::to_string(h.ranked)+","+std::to_string(h.paired)+","+std::to_string(h.layered)+"\n"+h.body_binding;
        }
        else if(mode=="frame"&&n<=1)out=ghx::research::expand_v10_frame(wire,n==1);
        else throw std::runtime_error("invalid mode");
        std::cout.write(out.data(),std::streamsize(out.size()));
        std::cout.flush();
        if(!std::cout){std::cerr<<"output failure\n";return 2;}
        return 0;
    }catch(const std::runtime_error& e){
        // The envelope's explicit validation failures use runtime_error.
        std::cerr<<e.what()<<'\n';return 1;
    }catch(const std::exception& e){
        // Unexpected library/resource errors must not pass rejection tests.
        std::cerr<<"unexpected exception: "<<e.what()<<'\n';return 2;
    }
}
