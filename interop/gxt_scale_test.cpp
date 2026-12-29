#include "gxt_engine.hpp"
#include <iostream>
int main() {
    using namespace ghx_trial;
    constexpr size_t count=1000001;
    auto bits=[](double value){return std::bit_cast<uint64_t>(value);};
    std::vector<Row> rows;
    rows.reserve(count);
    for(size_t i=0;i<count;++i)
        rows.push_back({bits(double(i/2)),(i/2)%8,bits(i%4<2?125.5:0),i/500000,0});
    auto zip=write_chart(rows,{{"song.json",R"({"song":"scale","bpm":120})"},
                               {"sections.json","[{},{},{}]"},{"types.json","[]"}});
    Bundle bundle(zip,UINT32_MAX,zip.size());
    gh::StreamedNotes notes;
    std::string skeleton;
    import_chart(bundle,skeleton,notes);
    if(notes.rawCount!=count || notes.notes.size()!=count ||
       notes.rangeStart!=std::vector<uint32_t>{0,500000,1000000,1000001}) return 1;
    for(size_t i=0;i<count;++i) {
        const auto& n=notes.notes[i];
        if(bits(n.time)!=rows[i][0] || bits(n.length)!=rows[i][2] ||
           n.noteData()!=int(rows[i][1]) || n.stack!=1) return 2;
    }
    std::cout << count << " explicit records, " << zip.size() << " bytes\n";
}
