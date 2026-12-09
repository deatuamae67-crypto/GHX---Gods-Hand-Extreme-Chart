// Input selector: note JSON or edit plan. No archive or hash barriers.
#include "ghx/reader.hpp"
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <stdexcept>
#include <string_view>
extern "C" int LLVMFuzzerTestOneInput(const std::uint8_t* data,std::size_t n){
    if(n<2 || n>65536)return 0;
    std::string_view input(reinterpret_cast<const char*>(data+1),n-1);
    try{
        if(data[0]&1){
            auto edits=ghx::parse_edit_plan(input);
            if(edits.size()>100000)std::abort();
            for(const auto& edit:edits){
                if(edit.kind!=ghx::EditOperation::Kind::erase)ghx::validate_note_json(edit.note);
            }
        }else ghx::validate_note_json(input);
    }catch(const std::runtime_error&){}
    return 0;
}
