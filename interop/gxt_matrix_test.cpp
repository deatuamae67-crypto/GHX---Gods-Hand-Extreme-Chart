#include "gxt_writer.hpp"
#include <fstream>
int main(int argc,char** argv){
    using namespace ghx_trial;
    auto bits=[](double t){return std::bit_cast<uint64_t>(t);};
    std::vector<Row> rows;
    for(unsigned i=0;i<512;++i)
        for(unsigned lane:{0,3,3,31,32,2047})
            rows.push_back({bits(i*125.),lane,bits(250.),i/256,0});
    auto zip=write_chart(rows,{{"song.json",R"({"song":"probe","bpm":120})"},
        {"sections.json",R"([{},{"changeBPM":true,"bpm":180}])"},{"types.json","[]"}});
    if(argc==2) std::ofstream(argv[1],std::ios::binary).write(reinterpret_cast<const char*>(zip.data()),zip.size());
}
