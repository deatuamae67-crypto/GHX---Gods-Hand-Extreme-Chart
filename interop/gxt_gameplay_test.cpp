#include "gxt_engine.hpp"
#include <iostream>

int main() {
    using namespace ghx_trial;
    auto bits=[](double v){return std::bit_cast<uint64_t>(v);};
    Row hold{bits(100.25),1,bits(250.5),0,0};
    std::vector<Row> rows{hold,hold,{bits(500),2,0,0,0}};
    auto data=write_chart(rows,{{"song.json",R"({"song":"probe","bpm":120,"speed":1})"},
        {"sections.json",R"([{"lengthInSteps":16,"mustHitSection":true}])"},{"types.json","[]"}});
    Bundle bundle(data,3,data.size());
    gh::StreamedNotes sn;
    std::string skeleton,error;
    import_chart(bundle,skeleton,sn);
    gh::Chart c;
    if(!gh::parseChartStreamed(skeleton,sn,"normal",c,error,true)) {
        std::cerr<<error<<'\n';
        return 1;
    }
    if(c.notes.size()!=3 || !c.preserveIndividualNotes || c.compressedSpam ||
       c.playerNotes+c.opponentNotes!=gh::Count(3)) return 2;
    unsigned holds=0;
    for(const auto& n:c.notes) {
        if(n.count32()!=1) return 3;
        if(n.time==100.25 && n.length==250.5f && n.lane==1) ++holds;
    }
    return holds==2?0:4;
}
