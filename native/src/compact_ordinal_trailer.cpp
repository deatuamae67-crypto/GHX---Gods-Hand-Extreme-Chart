#include "ghx/compact_ordinal_trailer.hpp"
#include <algorithm>
#include <limits>
#include <stdexcept>
#include <string>

namespace ghx::research {
namespace {
using U=std::uint64_t;
void need(bool ok,const char* msg){if(!ok)throw std::runtime_error(msg);}
constexpr U minimum=60+105+5;
}
CompactOrdinalExtent parse_compact_trailer(std::string_view tail,U size){
    need(size>=minimum && tail.size()==std::min<U>(14,size),"compact trailer extent");
    need(tail.substr(tail.size()-4)=="GHX7","compact trailer magic");
    U index=0;
    for(unsigned j=0;j<10;++j){
        unsigned b=static_cast<unsigned char>(tail[tail.size()-5-j]);
        need(j<9 || b<=1,"compact index varint overflow");
        index|=U(b&127)<<(7*j);
        if(b<128){
            need(!j || b,"noncanonical compact trailer");
            U trailer=5+j;
            need(index>=105 && index<=size-trailer-60,"compact index extent");
            return {size-trailer-index,index,trailer};
        }
    }
    throw std::runtime_error("compact index varint overflow");
}
CompactOrdinalExtent read_compact_trailer(std::istream& stream,U size){
    need(size>=minimum && size<=static_cast<U>(std::numeric_limits<std::streamoff>::max()),"archive extent");
    stream.seekg(0,std::ios::end);auto end=stream.tellg();
    need(end>=0 && static_cast<U>(end)==size,"physical archive extent");
    auto n=static_cast<std::size_t>(std::min<U>(14,size));
    stream.seekg(static_cast<std::streamoff>(size-n));
    std::string tail(n,'\0');
    need(bool(stream)&&bool(stream.read(tail.data(),static_cast<std::streamsize>(n))),"short trailer read");
    return parse_compact_trailer(tail,size);
}
}
