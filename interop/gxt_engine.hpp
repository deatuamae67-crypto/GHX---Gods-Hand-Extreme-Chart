#pragma once
#include "gxt_writer.hpp"
#include "chart_stream.hpp"

namespace ghx_trial {
// Resident import contract: song.json is the inner song object. Section
// references index sections.json directly, including empty sections.
inline void import_chart(Bundle& b, std::string& skeleton, gh::StreamedNotes& dest) {
    auto check=[](bool ok){if(!ok) throw std::invalid_argument("invalid GXT song profile");};
    const auto& meta=b.metadata();
    json::Document song, sections, types;
    check(song.parse(meta.at("song.json")) && song.root().type==json::Type::Object &&
          sections.parse(meta.at("sections.json")) && types.parse(meta.at("types.json")));
    check(!meta.contains("stage.json") && !meta.contains("chart.json"));
    gh::StreamedNotes sn;
    sn.preserveIndividualNotes=true;
    check(types.size(types.root())<=4095);
    for(size_t i=0;i<types.size(types.root());++i) {
        const auto& t=types.at(types.root(),i);
        check(t.type==json::Type::String);
        sn.types.emplace_back(types.str(t));
    }
    std::string out="{\"song\":{";
    auto fields=[&](auto& doc,const auto& obj,std::string_view reserved){
        check(obj.type==json::Type::Object);
        for(size_t j=0;j<doc.size(obj);++j){
            auto key=doc.keyAt(obj,j);
            if(key==reserved) {
                const auto& arr=doc.valAt(obj,j);
                check(arr.type==json::Type::Array && !doc.size(arr));
                continue;
            }
            json::Document::dumpString(key,out);
            out+=':';
            doc.dump(doc.valAt(obj,j),out);
            out+=',';
        }
    };
    fields(song,song.root(),"notes");
    if(meta.contains("events.json")){
        check(!song.get(song.root(),"events"));
        out+="\"events\":"+meta.at("events.json")+",";
    }
    out+="\"notes\":[";
    uint64_t ordinal=0;
    for(size_t i=0;i<sections.size(sections.root());++i){
        if(i) out+=',';
        out+='{';
        fields(sections,sections.at(sections.root(),i),"sectionNotes");
        out+="\"sectionNotes\":[{\"__gh_stream\":"+std::to_string(i)+"}]}";
        sn.rangeStart.push_back(static_cast<uint32_t>(ordinal));
        while(ordinal<b.count()){
            auto row=b.at(ordinal);
            check(row[3]>=i);
            if(row[3]!=i) break;
            gh::StreamedNote note;
            note.time=std::bit_cast<double>(row[0]);
            double length=std::bit_cast<double>(row[2]);
            check(std::isfinite(note.time) && std::isfinite(length) && length>=0 &&
                  length<=std::numeric_limits<float>::max() && double(float(length))==length &&
                  row[1]<2048);
            note.length=float(length);
            note.setNoteData(int(row[1]));
            ++sn.dataCount[row[1]];
            sn.maxData=std::max(sn.maxData,int(row[1]));
            note.setTypeIdx(uint16_t(row[4]));
            sn.notes.push_back(note);
            ++ordinal;
        }
    }
    check(ordinal==b.count());
    sn.rangeStart.push_back(static_cast<uint32_t>(ordinal));
    sn.rawCount=ordinal;
    out+="]}}";
    skeleton.swap(out);
    dest=std::move(sn);
}
}
