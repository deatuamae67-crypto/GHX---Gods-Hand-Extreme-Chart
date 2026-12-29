#pragma once
#include "gxt_notes.hpp"
#include "json.hpp"
#include <map>
#include <optional>
#include <string>

namespace ghx_trial {
// Strict writer profile: contiguous members, no descriptors, comments or
// split disks. Borrow the immutable ZIP bytes for the entire session.
class Bundle {
    using Bytes = std::span<const unsigned char>;
    using U = std::uint64_t;
    std::map<std::string,std::string> meta;
    std::optional<Notes> notes;
    U sections=0, types=0;

    static void check(bool valid) {
        if (!valid) throw std::runtime_error("invalid GXT bundle");
    }
    static Bytes slice(Bytes b, U pos, U length) {
        check(pos<=b.size() && length<=b.size()-pos);
        return b.subspan(pos,length);
    }
    static U field(Bytes b, U pos, unsigned n=2) {
        U x=0;
        auto data=slice(b,pos,n);
        for (unsigned i=0;i<n;++i) x |= U(data[i]) << (8*i);
        return x;
    }
    static std::string inflate_json(Bytes data, U size) {
        std::string out(size+1,0);
        z_stream z{};
        z.next_in=const_cast<Bytef*>(data.data());
        z.avail_in=data.size();
        z.next_out=reinterpret_cast<Bytef*>(out.data());
        z.avail_out=out.size();
        check(inflateInit2(&z,-MAX_WBITS)==Z_OK);
        int status=inflate(&z,Z_FINISH);
        inflateEnd(&z);
        check(status==Z_STREAM_END && z.total_in==data.size() && z.total_out==size);
        out.resize(size);
        return out;
    }
public:
    explicit Bundle(Bytes zip, U max_notes, U max_bytes) {
        check(zip.size()>=22 && zip.size()<=max_bytes && zip.size()<UINT32_MAX);
        auto end=zip.last(22);
        check(field(end,0,4)==0x06054b50 && !field(end,4,4) && !field(end,20));
        U count=field(end,10), start=field(end,16,4);
        check(count>=3 && count<=7 && count==field(end,8) &&
              start+field(end,12,4)==zip.size()-22);
        U local=0, cursor=start, budget=8u<<20;
        for (U i=0;i<count;++i) {
            auto h=slice(zip,cursor,46);
            U len=field(h,28), method=field(h,10), crc=field(h,16,4);
            U compressed=field(h,20,4), size=field(h,24,4);
            check(field(h,0,4)==0x02014b50 && !field(h,8) && !field(h,30,4) &&
                  !field(h,34) && field(h,42,4)==local && len<=16);
            auto key=slice(zip,cursor+46,len);
            std::string name(key.begin(),key.end());
            cursor+=46+len;
            auto l=slice(zip,local,30);
            check(field(l,0,4)==0x04034b50 && !field(l,6) && field(l,8)==method &&
                  field(l,14,4)==crc && field(l,26)==len);
            local+=30;
            auto local_name=slice(zip,local,len);
            check(std::equal(key.begin(),key.end(),local_name.begin()));
            local+=len;
            U extra=field(l,28);
            if (extra) {
                check(name=="GXNOTES1.gxt" && extra==20 && field(l,18,8)==UINT64_MAX &&
                      field(zip,local,4)==0x00100001 && field(zip,local+4,8)==size &&
                      field(zip,local+12,8)==compressed);
            } else check(field(l,18,4)==compressed && field(l,22,4)==size);
            local+=extra;
            auto data=slice(zip,local,compressed);
            local+=compressed;
            check(local<=start && (method==8 || (method==0 && size==compressed)));
            if (name=="GXNOTES1.gxt") {
                check(!notes && method==0 && crc32(0,data.data(),data.size())==crc);
                notes.emplace(data,max_notes);
                continue;
            }
            check(name=="sections.json" || name=="types.json" || name=="song.json" ||
                  name=="stage.json" || name=="chart.json" || name=="events.json");
            check(!meta.contains(name) && size<=budget);
            budget-=size;
            auto& text=meta[name];
            text=method ? inflate_json(data,size) : std::string(data.begin(),data.end());
            check(crc32(0,reinterpret_cast<const Bytef*>(text.data()),text.size())==crc);
            json::Document doc;
            check(doc.parse(text));
            if (name=="sections.json" || name=="types.json") {
                check(doc.root().type==json::Type::Array);
                (name=="sections.json"?sections:types)=doc.size(doc.root());
            }
        }
        check(local==start && cursor==zip.size()-22 && notes &&
              meta.contains("sections.json") && meta.contains("types.json"));
    }

    const auto& metadata() const { return meta; }
    U count() const { return notes->count(); }
    auto at(U index) {
        auto row=notes->at(index);
        check(row[3]<sections && row[4]<=types);
        return row;
    }
    void verify() {
        for (U i=0;i<count();++i) at(i);
    }
};
}
