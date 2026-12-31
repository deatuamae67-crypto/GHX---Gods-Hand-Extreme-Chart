#pragma once
#include "gxt_bundle.hpp"
#include <bit>
#include <cmath>
#include <limits>

namespace ghx_trial {
// Resident writer. Rows are binary64 milliseconds, raw lane, binary64
// duration in milliseconds, section ordinal and type ID.
using Row = std::array<uint64_t,5>;
using Buffer = std::vector<unsigned char>;
inline Buffer write_chart(std::span<const Row> rows, const std::map<std::string,std::string>& meta) {
    auto check=[](bool ok){if(!ok) throw std::invalid_argument("invalid GXT export");};
    check(rows.size()<=(uint64_t(65536)*65536-1)/5 && meta.size()<=6 && !meta.contains("GXNOTES1.gxt"));
    size_t budget=8u<<20;
    for(const auto& [name,text]:meta) {
        check(name.size()<=16 && text.size()<=budget);
        budget-=text.size();
    }
    for(size_t i=0;i<rows.size();++i) {
        auto r=rows[i];
        double d=std::bit_cast<double>(r[2]);
        check(std::isfinite(std::bit_cast<double>(r[0])) && std::isfinite(d) &&
              d>=0 && d<=std::numeric_limits<float>::max() && double(float(d))==d &&
              r[1]<2048 && r[4]<=4095 && (!i || rows[i-1][3]<=r[3]));
    }
    auto put=[](Buffer& b,uint64_t v,int n){
        for(int i=0;i<n;++i) b.push_back(static_cast<unsigned char>(v>>(8*i)));
    };
    auto append=[](Buffer& out,const auto& data){out.insert(out.end(),data.begin(),data.end());};
    size_t width=1280;
    while (5*rows.size()/width>=65536) width=std::min<size_t>(width*2,65536);
    size_t words=1+5*rows.size(), blocks=(words+width-1)/width;
    Buffer payload, hashes, directory;
    put(directory,0,1); put(directory,blocks,4); put(directory,0,8);
    for(size_t i=0;i<blocks;++i) {
        size_t n=std::min(width,words-i*width);
        Buffer raw;
        for(size_t j=0;j<n;++j) {
            size_t k=i*width+j;
            put(raw,k?rows[(k-1)/5][(k-1)%5]:0x315345544f4e5847ULL,8);
        }
        auto compress=[&](const Buffer& input,unsigned mode){
            uLongf len=compressBound(input.size());
            Buffer data;
            put(data,0,1); put(data,mode,1); put(data,n,4);
            data.resize(6+len);
            check(compress2(data.data()+6,&len,input.data(),input.size(),6)==Z_OK);
            data.resize(6+len);
            return data;
        };
        Buffer data=compress(raw,0);
        // Keep one leading word and any incomplete tail unchanged. Each
        // complete record still owns one slot in each of five columns.
        if (width%5==0 && n>=6) {
            const size_t count=(n-1)/5, base=i*width/5;
            Buffer columns(raw.begin(),raw.begin()+8);
            for(size_t j=0;j<count;++j) put(columns,rows[base+j][0],8);
            std::vector<uint64_t> masks(count);
            size_t start=0;
            for(size_t j=0;j<count;++j) {
                const auto& row=rows[base+j];
                const auto lane=row[1];
                if(j==0 || row[0]!=rows[base+j-1][0] || row[3]!=rows[base+j-1][3] ||
                   lane<=rows[base+j-1][1] || lane/32!=rows[base+j-1][1]/32) start=j;
                masks[start]|=((lane/32)<<32) | (uint64_t(1)<<(lane%32));
            }
            for(auto mask:masks) put(columns,mask,8);
            for(unsigned k=2;k<5;++k)
                for(size_t j=0;j<count;++j) put(columns,rows[base+j][k],8);
            columns.insert(columns.end(),raw.begin()+8*(1+5*count),raw.end());
            auto candidate=compress(columns,6);
            if(candidate.size()<data.size()) data.swap(candidate);
        }
        constexpr char label[]="GHX-trial-block";
        Buffer digest_input(label,label+sizeof label);
        put(digest_input,i,8); put(digest_input,data.size(),8); append(digest_input,data);
        std::array<unsigned char,32> hash{};
        check(SHA256(digest_input.data(),digest_input.size(),hash.data())!=nullptr);
        check(data.size()<UINT32_MAX-payload.size());
        append(hashes,hash); append(payload,data); put(directory,payload.size(),8);
    }
    check(uint64_t(payload.size())+hashes.size()+directory.size()+28<UINT32_MAX);
    Buffer notes={'G','X','T','2'};
    put(notes,width,4); put(notes,words,8); put(notes,payload.size(),8);
    put(notes,directory.size(),4);
    append(notes,payload); append(notes,directory); append(notes,hashes);
    Buffer zip, central;
    auto member=[&](std::string name,const Buffer& data){
        check(uint64_t(zip.size())+30+name.size()+data.size()<UINT32_MAX);
        auto offset=zip.size();
        Buffer fields;
        put(fields,20,2); put(fields,0,6); put(fields,33,2);
        put(fields,crc32(0,data.data(),data.size()),4);
        put(fields,data.size(),4); put(fields,data.size(),4);
        put(fields,name.size(),2); put(fields,0,2);
        put(zip,0x04034b50,4); append(zip,fields); append(zip,name); append(zip,data);
        put(central,0x02014b50,4); put(central,20,2); append(central,fields);
        put(central,0,6); put(central,0,4); put(central,offset,4); append(central,name);
    };
    member("GXNOTES1.gxt",notes);
    for(const auto& [key,value]:meta) member(key,Buffer(value.begin(),value.end()));
    auto offset=zip.size();
    check(uint64_t(offset)+central.size()+22<UINT32_MAX);
    append(zip,central); put(zip,0x06054b50,4); put(zip,0,4);
    put(zip,meta.size()+1,2); put(zip,meta.size()+1,2);
    put(zip,central.size(),4); put(zip,offset,4); put(zip,0,2);
    Bundle verified(zip,rows.size(),zip.size());
    check(verified.metadata()==meta && verified.count()==rows.size());
    for(size_t i=0;i<rows.size();++i) check(verified.at(i)==rows[i]);
    return zip;
}
}
