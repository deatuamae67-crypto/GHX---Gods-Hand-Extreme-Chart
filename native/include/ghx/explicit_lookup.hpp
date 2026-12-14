#pragma once
#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <limits>
#include <memory>
#include <new>
#include <stdexcept>
#include <string_view>
#include <vector>

namespace ghx::research {
// Optional immutable, in-process snapshot. It retains the fully checked
// dictionary and the original packed ID bits of each physical frame.
// No decoded chart, repeat counts, external trust tokens or borrowed data.
class ExplicitLookup {
    using U=std::uint64_t;
    using V=std::string_view;
    static constexpr U stride=4096;
    struct Frame {
        U first=0;
        std::uint32_t count=0,ids=0,key_step=0;
        std::uint16_t width=0;
        bool one_section=false;
        std::unique_ptr<unsigned char[]> data;
    };
    std::unique_ptr<Frame[]> frames_;
    std::unique_ptr<std::size_t[]> anchors_;
    std::size_t blocks_=0,filled_=0;
    U limit_=0,used_=0,total_=0,seen_=0,buckets_=0,uniform_=0;
    bool ready_=false;
    friend class GhxoReader;
    friend class OrdinalReader;
    friend class ExplicitIdView;

    static void check(bool valid){
        if(!valid)throw std::runtime_error("explicit lookup invariant");
    }
    static std::uint32_t little32(const unsigned char* p){
        return std::uint32_t(p[0])|(std::uint32_t(p[1])<<8)|
               (std::uint32_t(p[2])<<16)|(std::uint32_t(p[3])<<24);
    }
    void discard(){*this=ExplicitLookup{};}
    void begin(U limit,U notes,std::size_t blocks){
        if(!limit||!notes||!blocks)return;
        // Bound every allocation before converting to the host size type.
        limit=std::min<U>(limit,std::numeric_limits<std::size_t>::max());
        if(blocks>limit/sizeof(Frame))return;
        const U overhead=blocks*sizeof(Frame);
        if((notes-1)/8+1>limit-overhead)return;
        frames_.reset(new(std::nothrow) Frame[blocks]);
        if(!frames_)return;
        limit_=limit;used_=overhead;blocks_=blocks;total_=notes;
    }
    template<class ReadPage>
    void append(U rows,unsigned width,V dictionary,const std::vector<V>& keys,
                std::size_t pages,ReadPage read){
        if(!frames_)return;
        check(!ready_&&filled_<blocks_&&rows&&rows<=total_-seen_&&rows<=(1u<<20)&&
              width&&width<=12&&!keys.empty()&&keys.size()<=4096&&dictionary.size()<=(8u<<20));
        // A key is the checked section, byte length and JSON. The
        // snapshot obtains lengths from strides or adjacent offsets.
        // Frames using one section store its four bytes only once.
        check(dictionary.size()>=8*keys.size()&&keys.front().size()>8);
        const auto first=keys.front();
        bool fixed=true,one=true;
        for(V key:keys){
            check(key.size()>8);
            fixed&=key.size()==first.size();
            one&=key.substr(0,4)==first.substr(0,4);
        }
        const unsigned prefix=one?4u:0u;
        const auto keys_bytes=dictionary.size()-(4+prefix)*keys.size()+prefix;
        const auto index_bytes=fixed?0u:keys_bytes+2*(keys.size()+1)<=65535?2u:4u;
        const auto offsets=index_bytes*(keys.size()+1);
        const auto ids=offsets+keys_bytes;
        const auto bits=(rows*width+7)/8;
        const U size=ids+bits+2; // at most three bytes per unaligned ID read
        if(size>limit_-used_){discard();return;}
        auto& f=frames_[filled_];
        f.data.reset(new(std::nothrow) unsigned char[std::size_t(size)]);
        if(!f.data){discard();return;}
        auto* p=f.data.get();
        f.key_step=fixed?std::uint32_t(first.size()-4-prefix):0;
        f.one_section=one;
        f.first=seen_;f.count=std::uint32_t(rows);f.width=std::uint16_t(width);f.ids=std::uint32_t(ids);
        if(one)std::memcpy(p,first.data(),4);
        auto pos=prefix+offsets;
        auto put_offset=[&](std::size_t i){
            for(unsigned k=0;k<index_bytes;++k)
                p[prefix+index_bytes*i+k]=static_cast<unsigned char>(pos>>(8*k));
        };
        for(std::size_t i=0;i<keys.size();++i){
            put_offset(i);
            auto key=keys[i];
            const auto length=key.size()-4-prefix;
            check(length<=ids-pos);
            if(!one){std::memcpy(p+pos,key.data(),4);pos+=4;}
            std::memcpy(p+pos,key.data()+8,key.size()-8);
            pos+=key.size()-8;
        }
        check(pos==ids);
        put_offset(keys.size());
        // Every supported interior page ends on a byte boundary.
        std::size_t n=0;
        for(std::size_t i=0;i<pages;++i){
            V page=read(i);
            check(page.size()<=bits-n);
            std::memcpy(p+ids+n,page.data(),page.size());
            n+=page.size();
        }
        check(n==bits);
        p[ids+n]=p[ids+n+1]=0;
        seen_+=rows;used_+=size;
        if(!filled_)uniform_=rows;
        else if(rows!=uniform_&&(filled_+1!=blocks_||rows>uniform_))uniform_=0;
        ++filled_;
    }
    void finish(){
        if(!frames_)return;
        check(filled_==blocks_&&seen_==total_);
        // Uniform frames, with an optional short tail, need no locator
        // array. Otherwise build the bounded directory only after all
        // frame counts and offsets have been verified.
        if(!uniform_){
            buckets_=(total_-1)/stride+1;
            if(buckets_>(limit_-used_)/sizeof(std::size_t)){discard();return;}
            anchors_.reset(new(std::nothrow) std::size_t[std::size_t(buckets_)]);
            if(!anchors_){discard();return;}
            used_+=buckets_*sizeof(std::size_t);
            std::size_t block=0;
            for(U bucket=0;bucket<buckets_;++bucket){
                while(block+1<blocks_&&frames_[block+1].first<=bucket*stride)++block;
                anchors_[std::size_t(bucket)]=block;
            }
        }
        ready_=true;
    }
public:
    struct Location {std::size_t block;U first,count;};
    struct Record {std::size_t block,row;std::uint32_t section;V note;};
    bool ready() const noexcept{return ready_;}
    U bytes() const noexcept{return ready_?used_:0;}
    U uniform_rows() const noexcept{return ready_?uniform_:0;}
    // The anchor contains the first ordinal of the bucket. At most 4095
    // further frames can start before the requested ordinal.
    Location locate(U ordinal) const{
        if(!ready_||ordinal>=total_)throw std::out_of_range("explicit lookup ordinal");
        std::size_t block;
        if(uniform_)block=std::size_t(ordinal/uniform_);
        else{
            const auto bucket=std::size_t(ordinal/stride);
            block=anchors_[bucket];
            if(ordinal-frames_[block].first>=frames_[block].count){
                auto end=block+std::min<std::size_t>(blocks_-block,1+ordinal%stride);
                if(bucket+1<buckets_)end=std::min(end,anchors_[bucket+1]+1);
                while(block+1<end){
                    const auto mid=block+(end-block)/2;
                    if(frames_[mid].first<=ordinal)block=mid;
                    else end=mid;
                }
            }
        }
        const auto& f=frames_[block];
        return {block,f.first,f.count};
    }
    // The returned view remains valid for the lifetime of this snapshot.
    Record at(U ordinal) const{
        const auto block=locate(ordinal).block;
        const auto& f=frames_[block];
        const auto row=std::size_t(ordinal-f.first);
        const auto bit=row*f.width;
        const auto* p=f.data.get();
        const auto* b=p+f.ids+bit/8;
        const unsigned window=unsigned(b[0])|(unsigned(b[1])<<8)|(unsigned(b[2])<<16);
        const auto id=(window>>(bit%8))&((1u<<f.width)-1);
        const auto* keys=p+(f.one_section?4:0);
        const auto* record=keys;
        std::size_t length=f.key_step;
        if(length)record+=std::size_t(id)*length;
        else{
            auto offset=[&](unsigned i){
                if(f.ids<=65535)return unsigned(keys[i*2])|(unsigned(keys[i*2+1])<<8);
                return unsigned(little32(keys+i*4));
            };
            auto start=offset(id);
            record=p+start;length=offset(id+1)-start;
        }
        auto section=little32(f.one_section?p:record);
        if(!f.one_section){record+=4;length-=4;}
        return {block,row,section,V(reinterpret_cast<const char*>(record),length)};
    }
};
}
