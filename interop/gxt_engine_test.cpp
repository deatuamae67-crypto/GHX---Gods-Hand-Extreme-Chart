#include "gxt_engine.hpp"
#include <cassert>
#include <fstream>
int main(int argc,char** argv){
    using namespace ghx_trial;
    auto bits=[](double x){return std::bit_cast<uint64_t>(x);};
    Row a{bits(100.25),3,bits(250.5),0,1};
    std::vector<Row> rows{a,a,{bits(450),1025,0,2,0}};
    auto data=write_chart(rows,{{"song.json",R"({"song":"probe","bpm":120})"},
                                {"sections.json","[{},{},{}]"},{"types.json","[\"tap\"]"}});
    Bundle b(data,3,65536);
    gh::StreamedNotes sn;
    std::string json;
    import_chart(b,json,sn);
    json::Document doc;
    assert(doc.parse(json));
    assert(sn.maxData==1025 && sn.dataCount[3]==2 && sn.dataCount[1025]==1);
    assert(sn.rawCount==3 && sn.notes.size()==3 && sn.preserveIndividualNotes);
    assert((sn.rangeStart==std::vector<uint32_t>{0,2,2,3}));
    assert(sn.notes[0].length==250.5f && sn.notes[1].time==100.25);
    assert(sn.notes[1].typeIdx()==1 && sn.notes[2].noteData()==1025);
    if(argc==2) std::ofstream(argv[1],std::ios::binary).write(reinterpret_cast<const char*>(data.data()),data.size());
}
