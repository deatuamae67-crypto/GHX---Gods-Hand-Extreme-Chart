#include "gxt_timeline.hpp"
#include <cassert>
#include <iostream>

using U=std::uint64_t;
struct Source {
    U reads=0, size=1000000;
    U count() const { return size; }
    std::array<U,1> at(U i) {
        assert(i<size);
        ++reads;
        return {i/3};
    }
};
int main() {
    using ghx_trial::Timeline;
    Source src;
    unsigned char archive[]={1,2,3};
    auto clock=[](U x){return std::int64_t(x)-100;};
    auto cache=Timeline::build(src,archive,1,src.size,clock);
    assert(src.reads==src.size);
    src.reads=0;
    auto c=Timeline::open(src,archive,1,src.size,clock,cache);
    assert(!src.reads);
    c.seek(-15);
    assert(src.reads<=9);
    U expected=255;
    assert(c.drain(-15,10,[&](auto,U id,auto){return id==expected++;})==3);
    std::cout << cache.size() << " bytes, " << src.reads << " reads after seek and drain\n";
    auto reject=[&](U id){
        try { Timeline::open(src,archive,id,src.size,clock,cache); }
        catch (const std::invalid_argument&) { return true; }
        return false;
    };
    assert(reject(2));
    archive[1]^=1;
    assert(reject(1));
    archive[1]^=1;
    cache[56]^=1;
    assert(reject(1));
    cache.pop_back();
    assert(reject(1));
    src.size=0;
    cache=Timeline::build(src,archive,1,0,clock);
    assert(!Timeline::open(src,archive,1,0,clock,cache).due(INT64_MAX));
}
