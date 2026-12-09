#pragma once
#include <string_view>
namespace ghx::detail {
inline unsigned lane_context(std::string_view lane,unsigned mask) {
    unsigned h=0;
    for(unsigned char b:lane)h=(31*h+b)&mask;
    return h;
}
inline unsigned combined_context(std::string_view lane,std::string_view tail,
                                 unsigned prior,unsigned mode) {
    unsigned h=lane_context(lane,63);
    if(mode&4){
        h=(31*h+255)&63;
        for(unsigned char b:tail)h=(31*h+b)&63;
    }
    if(mode&8)h=(31*h+prior)&63;
    return h;
}
}
