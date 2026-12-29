#include "gxt_playback.hpp"
#include <array>
#include <cassert>
#include <vector>

using U=std::uint64_t;
using Row=std::array<U,5>;
struct Input {
    std::vector<Row> rows;
    U count() const { return rows.size(); }
    Row at(U i) const { return rows.at(i); }
};
int main() {
    Input src{{{20,1,7,0,0},{10,2,3,1,0},{10,2,3,1,0},{10,3,0,2,1}}};
    auto decode=[](U bits){return static_cast<std::int64_t>(bits)-15;};
    using Cursor=ghx_trial::Playback<Input>;
    try { Cursor invalid(src,3,decode); return 1; }
    catch (const std::length_error&) {}
    Cursor c(src,4,decode);
    std::vector<U> seen;
    auto emit=[&](auto tick,U ordinal,Row row){
        assert(row==src.at(ordinal) && decode(row[0])==tick);
        seen.push_back(ordinal);
        return true;
    };
    assert(!c.due(-6) && c.due(-5));
    assert(!c.drain(5,0,emit));
    assert(c.drain(-5,2,emit)==2 && c.due(-5));
    c.pause(true);
    assert(!c.drain(5,10,emit));
    c.pause(false);
    assert(!c.drain(5,1,[](auto...){return false;}));
    assert(c.drain(5,10,emit)==2 && !c.due(5));
    assert((seen==std::vector<U>{1,2,3,0}));
    c.seek(-5);
    assert(c.drain(-5,1,emit)==1 && seen.back()==1);
    c.seek(0);
    assert(!c.due(4) && c.due(5));
    c.seek(6);
    assert(!c.due(100));
    Input empty;
    Cursor zero(empty,0,decode);
    zero.seek(0);
    assert(!zero.due(0));
}
