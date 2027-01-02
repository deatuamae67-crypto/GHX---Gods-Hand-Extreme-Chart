#include "ghx/writer.hpp"
#include "automatic.hpp"
#include "ghx/temporal.hpp"
#include "limits.hpp"
#include <rapidjson/document.h>
#include <openssl/sha.h>
#include <openssl/evp.h>
#include <cstdio>
#include <algorithm>
#include <zlib.h>
#include <deque>
#include <future>
#include <thread>
#include <mutex>
#include <condition_variable>
#include <limits>
#include <map>
#include <stdexcept>
#include <utility>
namespace ghx {
namespace {
using U=std::uint64_t;
using S=std::string;
using V=std::string_view;
void check(bool b,const char* msg) { if(!b) throw std::runtime_error(msg); }
void le(S& out,U n,unsigned bytes=4) {
    for(unsigned i=0;i<bytes;++i) out.push_back(char((n>>(8*i))&255));
}
S hash(V data) {
    unsigned char digest[SHA256_DIGEST_LENGTH];
    check(SHA256(reinterpret_cast<const unsigned char*>(data.data()),data.size(),digest)!=nullptr,"SHA-256 failure");
    return S(reinterpret_cast<const char*>(digest),sizeof digest);
}
struct Result {
    S bytes;
    std::array<S,3> bounds;
    S prior{};
};
bool flat_automatic(const WriterOptions& options) {
    return options.profile==CompressionProfile::automatic && options.compressed_manifest &&
        !options.page_rows && !options.compact_blocks && !options.adaptive_blocks && !options.checkpoint_commit;
}
Result encode(V raw,U rows,WriterOptions options,bool single_block=false) {
    S prior;
    auto encoded=options.checkpoint_encoder?options.checkpoint_encoder(raw,rows):
                 flat_automatic(options)?detail::automatic_block(raw,single_block?nullptr:&prior,single_block):
                 encode_block(raw,options.profile);
    if(options.models){auto candidate=encode_trained(raw,*options.models);
        if(!candidate.empty() && candidate.size()<encoded.payload.size())encoded={27,std::move(candidate)};
    }
    Result result;
    auto checksum=hash(raw);
    if(options.compact_blocks){
        auto var=[&](U n){while(n>=128){result.bytes.push_back(char((n&127)|128));n>>=7;}result.bytes.push_back(char(n));};
        result.bytes.push_back(char(encoded.codec));var(rows);var(raw.size());
    }else{
        result.bytes="BLK1";result.bytes.push_back(char(encoded.codec));result.bytes.append(3,'\0');
        le(result.bytes,rows);le(result.bytes,raw.size());
        if(!prior.empty()){
            result.prior=result.bytes;
            le(result.prior,prior.size());
            result.prior+=checksum;
            result.prior+=prior;
        }
        le(result.bytes,encoded.payload.size());
    }
    result.bytes+=checksum;
    result.bytes+=encoded.payload;
    if(options.indexed) result.bounds=temporal_bounds(raw);
    return result;
}
std::vector<Result> segment(V raw,U rows,WriterOptions options,unsigned depth=2) {
    std::vector<Result> whole;whole.push_back(encode(raw,rows,options));
    if(!options.adaptive_blocks || !depth || raw.size()<2048)return whole;
    std::size_t p=0,cut=0,section_cut=0,distance=std::numeric_limits<std::size_t>::max(),section_distance=distance;
    U count=0,left=0,section_left=0,previous=0;
    while(p<raw.size()) {
        check(raw.size()-p>=8,"truncated segmentation record");
        U n=0,section=0;
        for(unsigned i=0;i<4;++i){n|=U(static_cast<unsigned char>(raw[p+4+i]))<<(8*i);
            section|=U(static_cast<unsigned char>(raw[p+i]))<<(8*i);}
        if(count && section!=previous && p>=1024 && raw.size()-p>=1024){
            auto d=p*2>raw.size()?p*2-raw.size():raw.size()-p*2;
            if(d<section_distance){section_distance=d;section_cut=p;section_left=count;}
        }
        previous=section;
        check(n && n<=raw.size()-p-8,"invalid segmentation record");
        p+=8+static_cast<std::size_t>(n);++count;
        if(p>=1024 && raw.size()-p>=1024) {
            auto d=p*2>raw.size()?p*2-raw.size():raw.size()-p*2;
            if(d<distance){distance=d;cut=p;left=count;}
        }
    }
    check(count==rows,"segmentation count mismatch");
    if(!cut)return whole;
    std::size_t best_cost=whole.front().bytes.size()+64;
    auto try_cut=[&](std::size_t at,U n){
        auto a=segment(raw.substr(0,at),n,options,depth-1);
        auto b=segment(raw.substr(at),rows-n,options,depth-1);
        std::size_t cost=0;
        for(const auto& r:a)cost+=r.bytes.size()+64;
        for(const auto& r:b)cost+=r.bytes.size()+64;
        if(cost>=best_cost)return;
        best_cost=cost;
        for(auto& r:b)a.push_back(std::move(r));
        whole=std::move(a);
    };
    try_cut(cut,left);
    if(depth==2 && section_cut && section_cut!=cut)try_cut(section_cut,section_left);
    return whole;
}
// Recover ordinary physical frames and recompute their index bounds from
// exact source slices. No checkpoint-supplied temporal metadata is trusted.
std::vector<std::array<S,3>> verify_window(V raw,U rows,const std::vector<V>& frames,const WriterOptions& options){
    check(!frames.empty() && frames.size()<=4,"invalid checkpoint partition");
    std::vector<std::array<S,3>> results;std::size_t offset=0;U total=0;
    for(const auto& frame:frames){
        V data(frame);std::size_t pos=0;U n=0,size=0;unsigned codec=0;V checksum;
        auto integer=[&](unsigned width){
            check(width<=data.size()-pos,"short checkpoint frame integer");
            U value=0;for(unsigned i=0;i<width;++i)value|=U(static_cast<unsigned char>(data[pos++]))<<(8*i);return value;
        };
        auto var=[&](){
            U value=0;for(unsigned i=0;i<4;++i){
                auto b=integer(1);value|=(b&127)<<(7*i);
                if(b<128){check(!i || b,"noncanonical checkpoint integer");return value;}
            }throw std::runtime_error("oversized checkpoint integer");
        };
        if(options.compact_blocks){
            codec=static_cast<unsigned>(integer(1));n=var();size=var();
        }else{
            check(data.size()>=52 && data.substr(0,4)=="BLK1" && data.substr(5,3)==V("\0\0\0",3),"invalid checkpoint frame header");
            pos=4;codec=static_cast<unsigned>(integer(1));pos+=3;n=integer(4);size=integer(4);
            auto stored=integer(4);check(stored==data.size()-52,"checkpoint frame length mismatch");
        }
        check((codec<=26 || codec==30 || codec==35 || codec==40) && pos<=data.size() && data.size()-pos>32 &&
              data.size()-pos-32<=max_block && n>0 && n<=rows-total &&
              size>0 && size<=max_block && size<=raw.size()-offset && n<=size/8,
              "invalid checkpoint block");
        checksum=data.substr(pos,32);pos+=32;
        auto part=raw.substr(offset,static_cast<std::size_t>(size));
        check(hash(part)==checksum && decode_block(codec,data.substr(pos),static_cast<std::size_t>(size))==part,
              "checkpoint frame differs from source");
        std::size_t cursor=0;U count=0;
        while(cursor<part.size()){
            check(part.size()-cursor>=8,"checkpoint split cuts a record");
            U length=0;for(unsigned i=0;i<4;++i)length|=U(static_cast<unsigned char>(part[cursor+4+i]))<<(8*i);
            check(length>0 && length<=max_note && length<=part.size()-cursor-8,"checkpoint split cuts a record");
            cursor+=8+static_cast<std::size_t>(length);++count;
        }
        check(count==n,"checkpoint partition row mismatch");
        results.push_back(options.indexed?temporal_bounds(part):std::array<S,3>{});
        offset+=static_cast<std::size_t>(size);total+=n;
    }
    check(offset==raw.size() && total==rows,"checkpoint partition coverage mismatch");
    return results;
}
std::vector<Result> recover_window(V raw,U rows,const std::vector<S>& frames,const WriterOptions& options){
    std::vector<V> views;for(const auto& frame:frames)views.push_back(frame);
    auto bounds=verify_window(raw,rows,views,options);
    std::vector<Result> result;result.reserve(frames.size());
    for(std::size_t i=0;i<frames.size();++i)result.push_back(Result{frames[i],std::move(bounds[i])});
    return result;
}
enum class ManifestMode { standard, preset, sections };
// Keep only a smaller compressed envelope; avoid compressBound-sized
// allocations and platform-dependent 32-bit zlib aggregate counters.
S compress_manifest(V raw,unsigned prefix=4,ManifestMode mode=ManifestMode::standard) {
    if(raw.size()<=prefix || (prefix==4 && raw.size()>0xffffffffULL))return {};
    std::size_t stop=raw.size(),last=raw.size();
    if(mode==ManifestMode::sections){
        // These are compression hints only. Even a match inside a string
        // just changes a DEFLATE block boundary in the same byte stream.
        auto notes=raw.find(R"("notes":[)");
        if(notes==V::npos)return {};
        auto separator=raw.find("},{",notes);
        if(separator==V::npos)return {};
        stop=separator+2;
        auto close=raw.find("}]",stop);
        if(close==V::npos || close+1-stop<2048)return {};
        last=close+1;
    }
    S result;le(result,raw.size(),prefix);
    z_stream z{};
    check(deflateInit(&z,9)==Z_OK,"manifest compression init failed");
    struct Cleanup {z_stream* z;~Cleanup(){deflateEnd(z);}} guard{&z};
    if(mode!=ManifestMode::standard)check(deflateSetDictionary(&z,
        reinterpret_cast<const Bytef*>(manifest_dictionary.data()),
        static_cast<uInt>(manifest_dictionary.size()))==Z_OK,"manifest dictionary setup failed");
    std::array<unsigned char,65536> output{};
    std::size_t pos=0;
    for(;;) {
        if(!z.avail_in && pos<stop) {
            auto k=std::min<std::size_t>(1u<<20,stop-pos);
            z.next_in=reinterpret_cast<Bytef*>(const_cast<char*>(raw.data()+pos));
            z.avail_in=static_cast<uInt>(k);pos+=k;
        }
        z.next_out=output.data();z.avail_out=static_cast<uInt>(output.size());
        const int flush=pos<stop ? Z_NO_FLUSH : stop==raw.size() ? Z_FINISH : Z_BLOCK;
        auto r=deflate(&z,flush);
        check(r==Z_OK || r==Z_STREAM_END,"manifest compression failed");
        auto made=output.size()-z.avail_out;
        if(made>=raw.size()-result.size())return {};
        result.append(reinterpret_cast<const char*>(output.data()),made);
        if(r==Z_STREAM_END) {
            check(pos==raw.size() && !z.avail_in,"manifest compression incomplete");
            return result;
        }
        // Drain a full output buffer with the same flush before advancing.
        if(flush==Z_BLOCK && !z.avail_in && z.avail_out)
            stop=stop==last ? raw.size() : last;
    }
}
struct FlatManifest {S tag,bytes;bool plain_bounds=false;};
FlatManifest flat_manifest(S meta,const WriterOptions& options){
    S footer="GHXE";
    if(options.compressed_manifest) {
        auto candidate=compress_manifest(meta);
        if(!candidate.empty())footer="GHXZ";
        if(options.profile==CompressionProfile::automatic && meta.size()<=(1u<<20)){
            auto preset=compress_manifest(meta,4,ManifestMode::preset);
            if(!preset.empty() && preset.size()<=meta.size()/8){
                auto split=compress_manifest(meta,4,ManifestMode::sections);
                if(!split.empty() && split.size()<preset.size())preset=std::move(split);
            }
            if(!preset.empty() && (candidate.empty() || preset.size()<candidate.size())){
                candidate=std::move(preset);footer="GHXD";
            }
        }
        if(!candidate.empty())meta=std::move(candidate);
    }
    return {std::move(footer),std::move(meta)};
}
// Temporary disk files are owned by RAII, not retained in the output directory.
class Spool {
    std::unique_ptr<std::FILE,decltype(&std::fclose)> f_{std::tmpfile(),std::fclose};
public:
    Spool(){check(bool(f_),"cannot create page spool");}
    void write(V v){check(std::fwrite(v.data(),1,v.size(),f_.get())==v.size(),"page spool write failed");}
    void rewind(){
        check(std::fflush(f_.get())==0,"page spool flush failed");
        // SEEK_SET to zero is independent of the width of C long, but
        // use the platform large-file API explicitly for multi-GiB spools.
#ifdef _WIN32
        check(_fseeki64(f_.get(),0,SEEK_SET)==0,"page spool rewind failed");
#else
        check(::fseeko(f_.get(),0,SEEK_SET)==0,"page spool rewind failed");
#endif
    }
    std::size_t read(char* data,std::size_t n){
        auto got=std::fread(data,1,n,f_.get());
        check(!std::ferror(f_.get()),"page spool read failed");return got;
    }
};
enum class FlatLayout { refined, prior, original_time, original_short_time };
U flat_word(V field){
    U value=0;
    for(unsigned i=0;i<4;++i)value|=U(static_cast<unsigned char>(field[i]))<<(8*i);
    return value;
}
bool short_frame(V frame){
    return flat_word(frame.substr(8))<=detail::short_rows;
}
bool restore_prior(FlatLayout layout,V frame){
    return layout==FlatLayout::prior || (frame[4]==24 &&
        (layout==FlatLayout::original_time || (layout==FlatLayout::original_short_time && short_frame(frame))));
}
// One sequential scratch stream for all layouts. Each entry holds the
// alternative payload length (zero for a shared frame), the refined BLK1
// frame and, when present, just the alternative payload. Only its stored
// length differs in the header. Nothing here changes the archive format.
struct FlatTail {
    static constexpr std::size_t header=52, length_at=16;
    S buffer;
    std::unique_ptr<Spool> disk;
    U bytes=0,prior_bytes=0,refined_bytes=0,time_saved=0,short_saved=0;
    void put(V data){
        check(data.size()<=std::numeric_limits<U>::max()-bytes,"flat suffix overflow");
        if(!disk && buffer.size()+data.size()>(2u<<20)){
            disk=std::make_unique<Spool>();
            disk->write(buffer);
            S{}.swap(buffer);
        }
        if(disk)disk->write(data);
        else buffer.append(data);
        bytes+=data.size();
    }
    void append(V frame,V alternative){
        put(alternative.empty()?V("\0\0\0\0",4):alternative.substr(length_at,4));
        put(frame);
        if(!alternative.empty()){
            put(alternative.substr(header));
            if(frame[4]==24){
                time_saved+=alternative.size()-frame.size();
                if(short_frame(frame))short_saved+=alternative.size()-frame.size();
            }
        }
        prior_bytes+=alternative.empty()?frame.size():alternative.size();
        refined_bytes+=frame.size();
    }
    template<class Write> void emit(FlatLayout layout,Write write){
        if(disk)disk->rewind();
        V memory=buffer;
        std::array<char,65536> buf;
        U remaining=bytes,emitted=0;
        auto take=[&](std::size_t n)->V{
            check(n<=remaining && n<=buf.size(),"invalid flat suffix extent");
            remaining-=n;
            if(disk){
                check(disk->read(buf.data(),n)==n,"truncated flat suffix");
                return {buf.data(),n};
            }
            auto part=memory.substr(0,n);memory.remove_prefix(n);return part;
        };
        auto transfer=[&](U n,bool keep){
            while(n){
                auto chunk=take(static_cast<std::size_t>(std::min<U>(n,buf.size())));
                if(keep)write(chunk);
                n-=chunk.size();
            }
        };
        while(remaining){
            auto entry=take(4+header);
            auto frame=entry.substr(4);
            auto old=flat_word(entry),refined=flat_word(frame.substr(length_at));
            check(refined && refined<=max_block && old<=max_block,"invalid flat payload length");
            const bool replace=old && restore_prior(layout,frame);
            if(replace){
                write(frame.substr(0,length_at));
                write(entry.substr(0,4));
                write(frame.substr(length_at+4));
            }else write(frame);
            transfer(refined,!replace);
            transfer(old,replace);
            emitted+=header+(replace?old:refined);
        }
        auto expected=refined_bytes;
        if(layout==FlatLayout::prior)expected=prior_bytes;
        if(layout==FlatLayout::original_time)expected+=time_saved;
        if(layout==FlatLayout::original_short_time)expected+=short_saved;
        check(emitted==expected,"flat suffix size mismatch");
    }
};
struct FlatChoice {
    S prior_offsets,mixed_offsets,short_offsets;
    FlatTail tail;
    S last,last_prior;
    bool paired=false;

    // A frame affects later offsets only once it has a successor.
    // Keep the newest frame out of scratch until then.
    void stage(S frame,S alternative){
        // Adjacent identical packets share the reader's decoded window.
        // Keep their representation in sync if the first trial loses.
        paired=!alternative.empty() && alternative==last_prior;
        if(!last.empty())tail.append(last,last_prior);
        last=std::move(frame);
        last_prior=std::move(alternative);
    }
};
void var(S& s,U n){while(n>=128){s.push_back(char((n&127)|128));n>>=7;}s.push_back(char(n));}
using PageRow=SavedPageRow;
struct PageSpool {
    Spool pages,entries;
    std::vector<PageRow> rows;
    U bytes=0,blocks=0,entry_count=0;
    std::size_t charge=0,width;
    bool indexed;
    explicit PageSpool(std::size_t w,bool i):width(w),indexed(i){}
    void append(U offset,const std::array<S,3>& bounds){
        // Bound both candidate encodings before accumulating another row.
        std::size_t cost=96;
        if(indexed)for(const auto& b:bounds){check(b.size()<=max_note,"page bound exceeds limit");cost+=b.size();}
        check(cost<=max_block-charge,"page exceeds budget; choose fewer page rows");
        charge+=cost;rows.push_back({offset,indexed?bounds:std::array<S,3>{}});++blocks;
        if(rows.size()==width)flush();
    }
    void flush(){
        if(rows.empty())return;
        auto encoded=encode_saved_block_page(rows,indexed,bytes);
        auto& best=encoded.stored;auto& entry=encoded.entry;
        check(best.size()<=std::numeric_limits<U>::max()-bytes,"page spool offset overflow");
        entries.write(entry);pages.write(best);bytes+=best.size();++entry_count;
        rows.clear();charge=0;
    }
    template<class Write>
    S finish(U block_end,Write write,std::size_t group_width=0){
        flush();pages.rewind();std::array<char,65536> buf{};
        U copied=0;
        while(auto n=pages.read(buf.data(),buf.size())){write(V(buf.data(),n));copied+=n;}
        check(copied==bytes,"page spool size mismatch");
        entries.rewind();
        std::unique_ptr<EVP_MD_CTX,decltype(&EVP_MD_CTX_free)> ctx(EVP_MD_CTX_new(),EVP_MD_CTX_free);
        check(ctx && EVP_DigestInit_ex(ctx.get(),EVP_sha256(),nullptr)==1,"directory hash init failed");
        auto next_entry=[&](){
            check(entries.read(buf.data(),56)==56,"truncated entry spool");
            U offset=0;for(unsigned j=0;j<8;++j)offset|=U(static_cast<unsigned char>(buf[j]))<<(8*j);
            check(offset<=std::numeric_limits<U>::max()-block_end,"page offset overflow");
            S entry;le(entry,offset+block_end,8);entry.append(buf.data()+8,48);return entry;
        };
        auto emit=[&](V entry){
            check(EVP_DigestUpdate(ctx.get(),entry.data(),entry.size())==1,"directory hash failed");write(entry);
        };
        if(!group_width){for(U i=0;i<entry_count;++i)emit(next_entry());}
        else{
            check(group_width==16 || group_width==64 || group_width==256,"invalid group width");
            Spool body;U groups=entry_count/group_width+(entry_count%group_width!=0);
            check(groups<=std::numeric_limits<U>::max()/48,"group table overflow");
            U offset=groups*48;
            auto get=[](V v,unsigned at,unsigned n){U x=0;for(unsigned j=0;j<n;++j)x|=U(static_cast<unsigned char>(v[at+j]))<<(8*j);return x;};
            for(U i=0;i<entry_count;){
                U count=std::min<U>(group_width,entry_count-i),previous=0,next=0;S raw;
                for(U j=0;j<count;++j){
                    auto row=next_entry();auto pos=get(row,0,8),first=get(row,8,8),stored=get(row,16,4),size=get(row,20,4);
                    if(!j){var(raw,pos);next=pos;}
                    check(pos==next && first>previous && stored>0 && stored<=size && size<=max_block && stored<=std::numeric_limits<U>::max()-next,"invalid group page entry");
                    var(raw,first-previous);var(raw,stored);var(raw,size-stored);raw.append(row,24,32);
                    previous=first;next+=stored;
                }
                auto packed=compress_manifest(raw,0);const auto& data=packed.empty()?raw:packed;
                S entry;le(entry,offset,8);le(entry,data.size());le(entry,raw.size());entry+=hash(data);
                emit(entry);body.write(data);check(data.size()<=std::numeric_limits<U>::max()-offset,"group extent overflow");offset+=data.size();i+=count;
            }
            U written=groups*48;body.rewind();
            while(auto n=body.read(buf.data(),buf.size())){write(V(buf.data(),n));written+=n;}
            check(written==offset,"group body size mismatch");
        }
        check(entries.read(buf.data(),1)==0,"trailing entry spool data");
        std::array<unsigned char,32> digest{};unsigned len=0;
        check(EVP_DigestFinal_ex(ctx.get(),digest.data(),&len)==1 && len==32,"directory hash failed");
        S hex;constexpr char alphabet[]="0123456789abcdef";
        for(auto b:digest){hex+=alphabet[b>>4];hex+=alphabet[b&15];}return hex;
    }
};
struct SectionSpool {
    Spool pages,entries;
    S pending="[";
    U count=0,bytes=0,entry_count=0;
    std::size_t rows=0,width;
    explicit SectionSpool(std::size_t w):width(w){}
    void append(U ordinal,V skeleton){
        check(ordinal==count && ordinal<(U(1)<<32),"section ordinal mismatch");
        check(!skeleton.empty() && pending.size()<max_block &&
              skeleton.size()<=max_block-pending.size()-1 &&
              (!rows || skeleton.size()<max_block-pending.size()-1),
              "section page exceeds limit; choose fewer section rows");
        if(rows)pending.push_back(',');
        pending.append(skeleton);++count;++rows;
        if(rows==width)flush();
    }
    void append_stored(V stored,std::size_t raw,U n){
        check(!rows && n>0 && n<=width && count<= (U(1)<<32)-n &&
              !stored.empty() && stored.size()<=raw && raw<=max_block,
              "invalid copied section page");
        check(stored.size()<=std::numeric_limits<U>::max()-bytes,"section spool overflow");
        S entry;le(entry,bytes,8);le(entry,stored.size());le(entry,raw);entry+=hash(stored);
        entries.write(entry);pages.write(stored);bytes+=stored.size();++entry_count;count+=n;
    }
    void flush(){
        if(!rows)return;
        pending.push_back(']');
        auto packed=compress_manifest(pending,0);
        const auto& stored=packed.empty()?pending:packed;
        check(stored.size()<=std::numeric_limits<U>::max()-bytes,"section spool overflow");
        S entry;le(entry,bytes,8);le(entry,stored.size());le(entry,pending.size());entry+=hash(stored);
        entries.write(entry);pages.write(stored);bytes+=stored.size();++entry_count;
        pending="[";rows=0;
    }
    template<class Write>
    S finish(U start,Write write){
        flush();
        check(bytes<=std::numeric_limits<U>::max()-start,"section directory overflow");
        auto directory=start+bytes;
        std::array<char,65536> buf{};
        pages.rewind();U copied=0;
        while(auto n=pages.read(buf.data(),buf.size())){write(V(buf.data(),n));copied+=n;}
        check(copied==bytes,"section spool size mismatch");
        entries.rewind();
        std::unique_ptr<EVP_MD_CTX,decltype(&EVP_MD_CTX_free)> ctx(EVP_MD_CTX_new(),EVP_MD_CTX_free);
        check(ctx && EVP_DigestInit_ex(ctx.get(),EVP_sha256(),nullptr)==1,"section directory hash init failed");
        for(U i=0;i<entry_count;++i){
            check(entries.read(buf.data(),48)==48,"truncated section entry spool");
            U offset=0;for(unsigned j=0;j<8;++j)offset|=U(static_cast<unsigned char>(buf[j]))<<(8*j);
            check(offset<=bytes,"section offset overflow");
            S entry;le(entry,start+offset,8);entry.append(buf.data()+8,40);
            check(EVP_DigestUpdate(ctx.get(),entry.data(),entry.size())==1,"section directory hash failed");write(entry);
        }
        check(entries.read(buf.data(),1)==0,"trailing section entry spool data");
        std::array<unsigned char,32> digest{};unsigned len=0;
        check(EVP_DigestFinal_ex(ctx.get(),digest.data(),&len)==1 && len==32,"section directory hash failed");
        S hex;constexpr char alphabet[]="0123456789abcdef";
        for(auto b:digest){hex+=alphabet[b>>4];hex+=alphabet[b&15];}
        return ",\"section_count\":"+std::to_string(count)+
               ",\"section_rows\":"+std::to_string(width)+
               ",\"section_start\":"+std::to_string(start)+
               ",\"section_directory\":"+std::to_string(directory)+
               ",\"section_directory_sha256\":\""+hex+"\"";
    }
};
void append_bounded(S& dst,V value) {
    auto max_meta=limits::manifest_bytes();
    check(dst.size()<=max_meta && value.size()<=max_meta-dst.size(),"manifest exceeds limit");dst.append(value);
}
}
SavedPage encode_saved_block_page(const std::vector<SavedPageRow>& rows,bool indexed,U bytes){
    check(!rows.empty() && rows.size()<=4096,"invalid saved page rows");
    std::size_t charge=0;U previous=0;
    for(const auto& row:rows){
        check(row.offset>previous,"saved page offset order");previous=row.offset;
        std::size_t cost=96;
        if(indexed)for(const auto& b:row.bounds){check(b.size()<=max_note,"page bound exceeds limit");cost+=b.size();}
        check(cost<=max_block-charge,"page exceeds budget");charge+=cost;
    }
        S json="[",binary="PGD1";
        for(std::size_t i=0;i<rows.size();++i){
            const auto& row=rows[i];
            if(i){json+=",";var(binary,row.offset-rows[i-1].offset);}
            json+="["+std::to_string(row.offset);
            if(indexed)json+=",[\""+row.bounds[0]+"\",\""+row.bounds[1]+"\",\""+row.bounds[2]+"\"]";
            json+="]";
        }
        json+="]";
        if(indexed)for(unsigned j=0;j<3;++j)for(const auto& row:rows){var(binary,row.bounds[j].size());binary+=row.bounds[j];}
        S best;std::size_t raw_size=0;
        for(const auto* raw:{&json,&binary}){
            check(raw->size()<=max_block,"page exceeds block limit");
            auto compressed=compress_manifest(*raw,0);
            auto& candidate=compressed.empty()?*raw:compressed;
            if(best.empty() || candidate.size()<best.size() ||
               (candidate.size()==best.size() && raw->size()<raw_size)){
                best=candidate;raw_size=raw->size();
            }
        }

    S entry;le(entry,bytes,8);le(entry,rows.front().offset,8);
    le(entry,best.size());le(entry,raw_size);entry+=hash(best);
    return {std::move(best),std::move(entry)};
}
SavedPage encode_saved_section_page(const std::vector<S>& rows,U position){
    check(!rows.empty() && rows.size()<=4096,"invalid saved section page rows");
    S raw="[";
    for(std::size_t i=0;i<rows.size();++i){
        check(raw.size()<max_block && rows[i].size()<=max_block-raw.size()-1 &&
              (!i || rows[i].size()<max_block-raw.size()-1),"section page exceeds limit");
        if(i)raw+=',';raw+=rows[i];
    }
    raw+=']';auto packed=compress_manifest(raw,0);S stored=packed.empty()?raw:std::move(packed);
    S entry;le(entry,position,8);le(entry,stored.size());le(entry,raw.size());entry+=hash(stored);
    return {std::move(stored),std::move(entry)};
}
SavedPageRow parse_saved_page_row(V data,bool indexed){
    rapidjson::Document d;d.Parse<rapidjson::kParseValidateEncodingFlag|rapidjson::kParseIterativeFlag>(data.data(),data.size());
    check(!d.HasParseError() && d.IsArray() && d.Size()==2 && d[0].IsUint64(),"invalid saved row");
    SavedPageRow row{d[0].GetUint64(),{}};
    if(indexed){
        check(d[1].IsArray() && d[1].Size()==3,"invalid saved indexed bounds");
        for(unsigned j=0;j<3;++j){
            const auto& value=d[1][j];check(value.IsString() && value.GetStringLength()>0 && value.GetStringLength()<=max_note,"invalid saved bound");
            row.bounds[j].assign(value.GetString(),value.GetStringLength());
            check(row.bounds[j].find_first_not_of("0123456789eE+-.")==S::npos,"invalid saved decimal bound");
        }
    }else check(d[1].IsNull(),"unexpected saved index bounds");
    return row;
}
U write_trained_archive(Reader& reader,std::ostream& out,U limit){
    auto base=reader.base_revision();auto group_width=reader.directory_group_width();
    check(base==4 || base==6,"training requires untrained base revision 4 or 6");
    const auto count=reader.visit_all({},limit);
    TrainingHistogram hist{};
    auto raw_block=[&](std::size_t i,U& remaining){
        S raw;
        auto n=reader.visit_block(i,[&](const NoteRecord& note){
            le(raw,note.section);le(raw,note.json.size());raw.append(note.json);
        },remaining);
        check(n<=remaining,"training note budget exceeded");remaining-=n;
        return std::make_pair(std::move(raw),n);
    };
    U remaining=limit;
    for(std::size_t i=0;i<reader.blocks();++i){
        auto block=raw_block(i,remaining);accumulate_training(hist,block.first);
    }
    check(limit-remaining==count,"training count mismatch");
    auto models=normalize_training(hist);
    U position=0;
    auto write=[&](V v){
        check(v.size()<=std::numeric_limits<U>::max()-position,"archive offset overflow");
        out.write(v.data(),static_cast<std::streamsize>(v.size()));
        check(bool(out),"archive write failed");position+=v.size();
    };
    S header="GHX1";le(header,group_width?8:base+1);write(header);
    PageSpool spool(reader.directory_page_rows(),reader.indexed());
    remaining=limit;U used=0;
    for(std::size_t i=0;i<reader.blocks();++i){
        auto block=raw_block(i,remaining);
        auto physical=reader.compact_block_bytes(i);
        auto payload=encode_trained(block.first,models);
        S replacement;
        if(!payload.empty()){
            replacement.push_back(char(27));var(replacement,block.second);var(replacement,block.first.size());
            replacement+=hash(block.first);replacement+=payload;
        }
        spool.append(position,reader.indexed()?reader.block_bounds(i):std::array<S,3>{});
        if(!replacement.empty() && replacement.size()<physical.size()){write(replacement);++used;}
        else write(physical);
    }
    check(limit-remaining==count,"candidate count mismatch");
    spool.flush();auto end=position;
    check(spool.bytes<=std::numeric_limits<U>::max()-end,"directory offset overflow");
    auto directory=end+spool.bytes;
    auto digest=spool.finish(end,write,group_width);
    S meta="{\"chart\":";
    append_bounded(meta,reader.chart_json());
    append_bounded(meta,",\"notes\":"+std::to_string(count)+
        ",\"blocks\":"+std::to_string(reader.blocks())+
        ",\"page_rows\":"+std::to_string(reader.directory_page_rows())+
        ",\"block_end\":"+std::to_string(end)+
        ",\"directory\":"+std::to_string(directory)+
        ",\"directory_sha256\":\""+digest+"\",\"indexed\":"+
        (reader.indexed()?"true":"false"));
    if(base==6){
        SectionSpool sections(reader.section_page_rows());
        U left=reader.sections();
        for(U i=0;i<reader.section_pages();++i){
            auto page=reader.stored_section_page(i);
            auto n=std::min<U>(left,reader.section_page_rows());
            sections.append_stored(page.bytes,page.raw_size,n);left-=n;
        }
        check(!left,"section page count mismatch");
        append_bounded(meta,sections.finish(position,write));
    }
    append_bounded(meta,",\"models\":[");
    for(unsigned i=0;i<5;++i){
        if(i)append_bounded(meta,",");
        append_bounded(meta,"[");
        for(unsigned b=0;b<256;++b){
            if(b)append_bounded(meta,",");
            append_bounded(meta,std::to_string(models[i][b]));
        }
        append_bounded(meta,"]");
    }
    append_bounded(meta,"]");
    if(group_width)append_bounded(meta,",\"base_revision\":"+std::to_string(base+1)+",\"directory_groups\":"+std::to_string(group_width));
    append_bounded(meta,"}");
    S root(1,char(0));le(root,meta.size(),8);
    auto compressed=compress_manifest(meta,0);
    if(!compressed.empty()){root[0]=1;root+=compressed;}else root+=meta;
    auto offset=position;write(root);
    S footer=group_width?"GHP8":base==6?"GHP7":"GHP5";
    le(footer,offset,8);le(footer,root.size(),8);footer+=hash(root);write(footer);
    out.flush();check(bool(out),"archive flush failed");
    return used;
}
namespace {
// Tasks never touch output or checkpoint state. The caller limits the
// number of outstanding futures and drains them in source order.
class PrefixPool {
    std::mutex mutex_;
    std::condition_variable ready_;
    std::deque<std::function<void()>> jobs_;
    std::vector<std::thread> threads_;
    bool stopping_=false;
    void stop(){
        {std::lock_guard<std::mutex> lock(mutex_);stopping_=true;}
        ready_.notify_all();
        for(auto& thread:threads_)if(thread.joinable())thread.join();
    }
public:
    explicit PrefixPool(unsigned count){
        try{
            for(unsigned i=0;i<count;++i)threads_.emplace_back([this](){
                for(;;){
                    std::function<void()> job;
                    {std::unique_lock<std::mutex> lock(mutex_);
                     ready_.wait(lock,[&](){return stopping_ || !jobs_.empty();});
                     if(jobs_.empty())return;
                     job=std::move(jobs_.front());jobs_.pop_front();}
                    job();
                }
            });
        }catch(...){stop();throw;}
    }
    ~PrefixPool(){stop();}
    std::future<std::vector<Result>> submit(std::shared_ptr<const S> raw,U count,WriterOptions options){
        auto task=std::make_shared<std::packaged_task<std::vector<Result>()>>(
            [raw=std::move(raw),count,options=std::move(options)](){return segment(*raw,count,options);});
        auto result=task->get_future();
        {std::lock_guard<std::mutex> lock(mutex_);
         check(!stopping_ && jobs_.size()<4,"prefix worker queue exhausted");
         jobs_.emplace_back([task](){(*task)();});}
        ready_.notify_one();return result;
    }
};
}
struct PrefixChunkEncoder::Impl {
    WriterOptions options;
    std::unique_ptr<PrefixPool> pool;
    bool failed=false;
    Impl(WriterOptions settings,bool persistent):options(std::move(settings)){
        check(options.workers>=1 && options.workers<=4,"invalid prefix worker count");
        if(persistent && options.workers>1)pool=std::make_unique<PrefixPool>(options.workers);
    }
};
PrefixChunkEncoder::PrefixChunkEncoder(WriterOptions options,bool persistent_workers):
    impl_(std::make_unique<Impl>(std::move(options),persistent_workers)){}
PrefixChunkEncoder::~PrefixChunkEncoder()=default;
PrefixChunkResult PrefixChunkEncoder::encode(std::istream& in,std::ostream& frames,std::ostream& rows,U note_budget,const PrefixFrameVisitor& visitor){
    auto& session=*impl_;check(!session.failed,"prefix encoder session failed");
    auto options=session.options;check(note_budget<=options.max_notes,"prefix chunk note budget exceeds session budget");
    options.max_notes=note_budget;
    // If any input, callback or worker fails, prohibit reuse of the session.
    // Pool destruction drains bounded outstanding work and joins threads.
    session.failed=true;
    check(options.block_size>0 && options.block_size<=max_block && options.workers>=1 && options.workers<=4 &&
          !options.models && !options.checkpoint_encoder && !options.checkpoint_recover && !options.checkpoint_commit,
          "invalid prefix chunk encoder settings");
    PrefixChunkResult result;S raw;U count=0,previous=0;
    struct Task {std::shared_ptr<const S> raw;U count;std::future<std::vector<Result>> future;};
    std::deque<Task> pending;
    auto write=[&](std::ostream& out,V bytes){
        out.write(bytes.data(),static_cast<std::streamsize>(bytes.size()));check(bool(out),"prefix chunk write failed");
    };
    auto publish=[&](V input,U n,const std::vector<Result>& parts){
        std::vector<V> physical;for(const auto& part:parts)physical.push_back(part.bytes);
        // Verify the whole partition without copying any physical frame.
        auto bounds=verify_window(input,n,physical,options);
        for(std::size_t i=0;i<parts.size();++i){
            const auto& part=parts[i];const auto& bound=bounds[i];
            S row="["+std::to_string(result.bytes)+",";
            if(options.indexed)row+="[\""+bound[0]+"\",\""+bound[1]+"\",\""+bound[2]+"\"]";
            else row+="null";
            row+="]";
            check(row.size()<=max_block && part.bytes.size()<=std::numeric_limits<U>::max()-result.bytes &&
                  result.blocks<std::numeric_limits<U>::max(),"prefix chunk output overflow");
            if(visitor)visitor(row,part.bytes);
            else{S length;le(length,row.size());write(rows,length);write(rows,row);write(frames,part.bytes);}
            result.bytes+=part.bytes.size();++result.blocks;
        }
    };
    auto drain=[&](){
        auto& task=pending.front();auto parts=task.future.get();
        publish(*task.raw,task.count,parts);pending.pop_front();
    };
    auto flush=[&](){
        if(!count)return;
        S data;data.swap(raw);auto n=count;count=0;
        if(options.workers==1)publish(data,n,segment(data,n,options));
        else{
            auto shared=std::make_shared<const S>(std::move(data));
            auto future=session.pool?session.pool->submit(shared,n,options):
                std::async(std::launch::async,[shared,n,options](){return segment(*shared,n,options);});
            pending.push_back(Task{std::move(shared),n,std::move(future)});
            if(pending.size()>=options.workers)drain();
        }
    };
    while(true){
        S head(8,'\0');in.read(head.data(),8);auto got=in.gcount();
        if(got==0 && in.eof() && !in.bad())break;
        check(got==8 && !in.bad(),"truncated explicit record header");
        auto integer=[&](std::size_t offset){
            U value=0;for(unsigned i=0;i<4;++i)value|=U(static_cast<unsigned char>(head[offset+i]))<<(8*i);return value;
        };
        auto section=integer(0),n=integer(4);
        check(n>0 && n<=max_note && n+8<=max_block && result.notes<options.max_notes &&
              (!result.notes || section>=previous),"invalid explicit record extent, order or budget");
        S note(static_cast<std::size_t>(n),'\0');
        check(bool(in.read(note.data(),static_cast<std::streamsize>(n))),"truncated explicit note");
        validate_note_json(note);
        if(!raw.empty() && raw.size()+8+note.size()>options.block_size)flush();
        check(raw.size()+8+note.size()<=max_block,"prefix window too large");
        raw+=head;raw+=note;++count;++result.notes;previous=section;
    }
    flush();while(!pending.empty())drain();
    frames.flush();rows.flush();check(bool(frames) && bool(rows),"prefix chunk flush failed");
    session.failed=false;return result;
}
PrefixChunkResult encode_prefix_chunk(std::istream& in,std::ostream& frames,std::ostream& rows,WriterOptions options,const PrefixFrameVisitor& visitor){
    PrefixChunkEncoder encoder(options);
    return encoder.encode(in,frames,rows,options.max_notes,visitor);
}
struct Writer::Impl {
    std::ostream& out;
    WriterOptions options;
    S raw;
    U position=0,total=0,rows=0;
    std::uint32_t previous=0;
    bool finished=false,failed=false;
    struct Pending {std::shared_future<std::vector<Result>> task;S checkpoint_raw;U rows=0;};
    std::deque<Pending> pending;
    // One previous input window, never a dictionary of note aliases.
    S cached_raw;
    U cached_rows=0;
    std::vector<Result> cached_results;
    std::shared_future<std::vector<Result>> cached_future;
    S offsets,index,plain_index;
    static constexpr std::size_t trial_index_limit=64u<<10;
    std::unique_ptr<FlatChoice> choice;
    std::unique_ptr<PageSpool> spool;
    std::unique_ptr<SectionSpool> section_spool;
    Impl(std::ostream& o,WriterOptions opts):out(o),options(opts) {
        check(opts.block_size>0 && opts.block_size<=max_block,"invalid block target");
        check(opts.workers>=1 && opts.workers<=4,"workers must be 1..4");
        check(!opts.checkpoint_encoder || (opts.workers==1 && !opts.adaptive_blocks && !opts.models && !opts.reuse_identical_blocks),"checkpoint requires fixed single-worker encoding without cache or bank");
        check(bool(opts.checkpoint_recover)==bool(opts.checkpoint_commit) && (!opts.checkpoint_recover || (!opts.checkpoint_encoder && !opts.models && !opts.reuse_identical_blocks)),"invalid window checkpoint hooks");
        check(opts.page_rows<=4096 && (!opts.compact_blocks || opts.page_rows),"invalid page rows or compact layout");
        if(opts.page_rows)spool=std::make_unique<PageSpool>(opts.page_rows,opts.indexed);
        check(opts.section_rows<=4096 && (!opts.section_rows || (opts.compact_blocks && opts.page_rows)),"section pages require compact paged blocks");
        if(opts.section_rows)section_spool=std::make_unique<SectionSpool>(opts.section_rows);
        if(opts.models){
            check(opts.compact_blocks && opts.page_rows,"trained models require compact paged blocks");
            validate_model_bank(*opts.models);
            // Snapshot the bank so caller mutation cannot affect async workers.
            options.models=std::make_shared<const ModelBank>(*opts.models);
        }
        check(!opts.directory_groups || (opts.compact_blocks && opts.page_rows && (opts.directory_groups==16 || opts.directory_groups==64 || opts.directory_groups==256)),"invalid grouped writer layout");
        S header="GHX1";le(header,opts.directory_groups?8:section_spool?(opts.models?7:6):spool?(opts.compact_blocks?(opts.models?5:4):3):opts.indexed?2:1);write(header);
    }
    void write(V v) {
        check(v.size()<=std::numeric_limits<U>::max()-position,"archive offset overflow");
        out.write(v.data(),static_cast<std::streamsize>(v.size()));
        check(bool(out),"archive write failed");position+=v.size();
    }
    void publish(Result result) {
        if(spool){spool->append(position,result.bounds);write(result.bytes);return;}
        if(!choice && !result.prior.empty()){
            choice=std::make_unique<FlatChoice>();
            choice->prior_offsets=offsets;
        }
        auto offset=position;
        if(choice){
            const bool earlier_time=choice->tail.time_saved!=0;
            const bool earlier_short=choice->tail.short_saved!=0;
            choice->stage(std::move(result.bytes),std::move(result.prior));
            const auto& tail=choice->tail;
            check(tail.prior_bytes<=std::numeric_limits<U>::max()-position,"flat offset overflow");
            offset+=tail.refined_bytes;
            // Until both short and long ID 24 frames move an offset, the
            // long-only layout matches either all refinements or ID 8 alone.
            if(tail.short_saved && tail.short_saved<tail.time_saved){
                auto& table=choice->short_offsets;
                if(table.empty()){
                    const auto& id8=choice->mixed_offsets.empty()?choice->prior_offsets:choice->mixed_offsets;
                    table=earlier_short?id8:offsets;
                }
                table+=',';
                table+=std::to_string(offset+tail.short_saved);
            }
            // Until both codecs have shifted an offset, the ID 8-only
            // layout shares its prefix with one of the two existing tables.
            if(tail.time_saved && tail.time_saved<tail.prior_bytes-tail.refined_bytes){
                auto& mixed=choice->mixed_offsets;
                if(mixed.empty())mixed=earlier_time?choice->prior_offsets:offsets;
                mixed+=',';
                mixed+=std::to_string(offset+tail.time_saved);
            }
            auto& previous=choice->prior_offsets;
            if(!previous.empty())previous+=',';
            previous+=std::to_string(position+tail.prior_bytes);
        }
        if(!offsets.empty()) append_bounded(offsets,",");
        append_bounded(offsets,std::to_string(offset));
        if(options.indexed) {
            auto append=[&](S& table){
                if(!table.empty())append_bounded(table,",");
                append_bounded(table,"[\""+result.bounds[0]+"\",\""+result.bounds[1]+"\",\""+result.bounds[2]+"\"]");
            };
            append(index);
            if(options.profile==CompressionProfile::automatic && options.compressed_manifest &&
               index.size()<=trial_index_limit){
                for(auto& token:result.bounds)token=detail::plain_bound(token);
                append(plain_index);
            }
        }
        if(!choice)write(result.bytes);
    }
    void commit_window(V data,U count,const std::vector<Result>& results){
        if(!options.checkpoint_commit)return;
        std::vector<S> frames;for(const auto& r:results)frames.push_back(r.bytes);
        // Verify selected frames before making a journal window durable.
        (void)recover_window(data,count,frames,options);
        options.checkpoint_commit(data,count,frames);
    }
    void drain() {
        auto result=pending.front().task.get();
        if(options.checkpoint_commit)commit_window(pending.front().checkpoint_raw,pending.front().rows,result);
        pending.pop_front();for(auto& r:result)publish(std::move(r));
    }
    void flush(bool final=false) {
        if(!rows) return;
        auto count=rows;rows=0;
        S data;data.swap(raw);
        if(options.checkpoint_recover){
            auto recovered=options.checkpoint_recover(data,count);
            if(!recovered.empty()){
                check(pending.empty(),"recovered checkpoint after newly scheduled window");
                for(auto& r:recover_window(data,count,recovered,options))publish(std::move(r));
                return;
            }
            if(options.workers==1){
                auto results=segment(data,count,options);commit_window(data,count,results);
                for(auto& r:results)publish(std::move(r));
            }else{
                auto opts=options;
                // Worker only compresses; no journal or output access.
                opts.checkpoint_recover={};opts.checkpoint_commit={};opts.compressed_manifest=false;
                auto task=std::async(std::launch::async,[data, count, opts](){return segment(data,count,opts);}).share();
                pending.push_back(Pending{std::move(task),std::move(data),count});
                if(pending.size()>=options.workers)drain();
            }
            return;
        }
        // A sole frame has no later offset to move or other window to reuse it.
        if(final && count==total && flat_automatic(options) && !options.models && !options.checkpoint_encoder){
            publish(encode(data,count,options,true));
            return;
        }
        const bool hit=options.reuse_identical_blocks && count==cached_rows && data==cached_raw;
        if(!hit && options.reuse_identical_blocks){cached_raw=data;cached_rows=count;}
        if(options.workers==1) {
            if(options.reuse_identical_blocks){
                if(!hit)cached_results=segment(data,count,options);
                // Write every physical frame, even when compression is reused.
                for(const auto& r:cached_results)publish(r);
            }else for(auto& r:segment(data,count,options))publish(std::move(r));
        }else {
            if(hit)pending.push_back(Pending{cached_future,{},0});
            else {
                auto opts=options;
                auto task=std::async(std::launch::async,[data=std::move(data),count,opts]() mutable {
                    return segment(data,count,opts);
                }).share();
                if(options.reuse_identical_blocks)cached_future=task;
                pending.push_back(Pending{std::move(task),{},0});
            }
            if(pending.size()>=options.workers)drain();
        }
    }
};
Writer::Writer(std::ostream& out,WriterOptions options):impl_(std::make_unique<Impl>(out,options)){}
Writer::~Writer()=default;
void Writer::append(std::uint32_t section,V note) {
    auto& p=*impl_;
    check(!p.finished && !p.failed,"writer is closed");
    try {
        check(!note.empty() && note.size()<=max_note,"invalid note size");
        check(p.total<p.options.max_notes,"note budget exceeded");
        check(!p.total || section>=p.previous,"section order mismatch");
        if(p.section_spool)check(section==p.section_spool->count,"note must belong to current section");
        validate_note_json(note);
        if(!p.raw.empty() && p.raw.size()+8+note.size()>p.options.block_size) p.flush();
        check(p.raw.size()+8+note.size()<=max_block,"record exceeds block capacity");
        le(p.raw,section);le(p.raw,note.size());p.raw.append(note);
        ++p.rows;++p.total;p.previous=section;
    } catch(...) {p.failed=true;throw;}
}
void Writer::append_section(std::uint32_t section,V skeleton){
    auto& p=*impl_;
    check(!p.finished && !p.failed,"writer is closed");
    try{
        check(bool(p.section_spool),"section paging is not enabled");
        p.section_spool->append(section,skeleton);
    }catch(...){p.failed=true;throw;}
}
void Writer::adopt_prefix(std::istream& prefix,std::istream& rows,U prefix_bytes,U row_bytes,U notes,U blocks,const SavedPageFiles* saved){
    auto& p=*impl_;
    check(!p.finished && !p.failed && p.spool && p.position==8 && !p.total && !p.rows && !p.spool->blocks &&
          !p.options.models && prefix_bytes>=8 && notes<=p.options.max_notes && blocks<=notes,
          "invalid prefix adoption");
    try{
        auto read=[](std::istream& in,std::size_t n){
            S data(n,'\0');check(bool(in.read(data.data(),static_cast<std::streamsize>(n))),"truncated saved prefix or row");return data;
        };
        S expected="GHX1";le(expected,p.options.directory_groups?8:p.section_spool?6:p.options.compact_blocks?4:3);
        check(read(prefix,8)==expected,"saved prefix revision mismatch");
        U left=prefix_bytes-8;
        while(left){auto data=read(prefix,static_cast<std::size_t>(std::min<U>(left,1u<<20)));p.write(data);left-=data.size();}
        U used=0,previous=0,completed=0;
        if(saved){
            auto copy=[&](Spool& dest,const char* name,U length){
                std::ifstream in(saved->workspace/name,std::ios::binary);check(bool(in),"cannot open saved page spool");
                while(length){auto data=read(in,static_cast<std::size_t>(std::min<U>(length,1u<<20)));dest.write(data);length-=data.size();}
            };
            auto pages=blocks/p.options.page_rows;completed=pages*p.options.page_rows;
            check(pages<=std::numeric_limits<U>::max()/56 && saved->block_entries==pages*56 &&
                  saved->block_pending<=row_bytes,"invalid saved block page state");
            copy(p.spool->pages,"block_pages.bin",saved->block_pages);copy(p.spool->entries,"block_entries.bin",saved->block_entries);
            p.spool->bytes=saved->block_pages;p.spool->entry_count=pages;p.spool->blocks=completed;
            used=saved->block_pending;check(used<=U(std::numeric_limits<std::streamoff>::max()),"saved row seek range");
            rows.seekg(static_cast<std::streamoff>(used));check(bool(rows),"saved pending row seek failed");
            if(p.section_spool){
                U count=saved->sections/p.options.section_rows;
                check(saved->section_entries==count*48,"invalid saved section page state");
                copy(p.section_spool->pages,"section_pages.bin",saved->section_pages);
                copy(p.section_spool->entries,"section_entries.bin",saved->section_entries);
                p.section_spool->bytes=saved->section_pages;p.section_spool->entry_count=count;
                p.section_spool->count=count*p.options.section_rows;
            }
        }
        for(U i=completed;i<blocks;++i){
            check(row_bytes-used>=4,"truncated saved row length");auto head=read(rows,4);used+=4;U n=0;
            for(unsigned j=0;j<4;++j)n|=U(static_cast<unsigned char>(head[j]))<<(8*j);
            check(n && n<=max_block && n<=row_bytes-used,"invalid saved row extent");
            auto data=read(rows,static_cast<std::size_t>(n));used+=n;
            auto row=parse_saved_page_row(data,p.options.indexed);auto offset=row.offset;
            check(offset>previous && offset<prefix_bytes && (i || offset==8),"invalid saved block offset");
            p.spool->append(offset,row.bounds);previous=offset;
        }
        check(used==row_bytes && (blocks || prefix_bytes==8),"saved prefix/row count mismatch");
        p.total=notes;
    }catch(...){p.failed=true;throw;}
}
U Writer::finish(V skeleton) {
    auto& p=*impl_;
    check(!p.finished && !p.failed,"writer is closed");
    try {
        check(!skeleton.empty() && skeleton.size()<=limits::manifest_bytes(),"invalid skeleton length");
        if(p.section_spool)check(!p.total || p.previous<p.section_spool->count,"missing final section skeleton");
        p.flush(true);while(!p.pending.empty()) p.drain();
        if(p.spool) {
            // Flush last page before computing the directory start.
            p.spool->flush();
            auto end=p.position;
            check(p.spool->bytes<=std::numeric_limits<U>::max()-end,"directory offset overflow");
            auto directory=end+p.spool->bytes;
            auto digest=p.spool->finish(end,[&](V v){p.write(v);},p.options.directory_groups);
            S meta="{\"chart\":";
            append_bounded(meta,skeleton);
            append_bounded(meta,",\"notes\":"+std::to_string(p.total)+
                ",\"blocks\":"+std::to_string(p.spool->blocks)+
                ",\"page_rows\":"+std::to_string(p.options.page_rows)+
                ",\"block_end\":"+std::to_string(end)+
                ",\"directory\":"+std::to_string(directory)+
                ",\"directory_sha256\":\""+digest+"\",\"indexed\":"+
                (p.options.indexed?"true":"false"));
            if(p.section_spool)append_bounded(meta,p.section_spool->finish(p.position,[&](V v){p.write(v);}));
            if(p.options.models){
                append_bounded(meta,",\"models\":[");
                for(unsigned i=0;i<5;++i){
                    if(i)append_bounded(meta,",");
                    append_bounded(meta,"[");
                    for(unsigned b=0;b<256;++b){
                        if(b)append_bounded(meta,",");
                        append_bounded(meta,std::to_string((*p.options.models)[i][b]));
                    }
                    append_bounded(meta,"]");
                }
                append_bounded(meta,"]");
            }
            if(p.options.directory_groups)append_bounded(meta,",\"base_revision\":"+std::to_string(p.section_spool?(p.options.models?7:6):(p.options.models?5:4))+",\"directory_groups\":"+std::to_string(p.options.directory_groups));
            append_bounded(meta,"}");
            S root(1,char(0));le(root,meta.size(),8);
            auto compressed=compress_manifest(meta,0);
            if(!compressed.empty()){root[0]=1;root+=compressed;}else root+=meta;
            auto offset=p.position;p.write(root);
            S footer=p.options.directory_groups?"GHP8":p.section_spool?(p.options.models?"GHP7":"GHP6"):p.options.compact_blocks?(p.options.models?"GHP5":"GHP4"):"GHP3";le(footer,offset,8);le(footer,root.size(),8);footer+=hash(root);
            p.write(footer);p.out.flush();check(bool(p.out),"archive flush failed");
            p.finished=true;return p.total;
        }
        auto metadata=[&](V offsets){
            S meta="{\"chart\":";
            append_bounded(meta,skeleton);
            append_bounded(meta,",\"blocks\":[");
            append_bounded(meta,offsets);
            append_bounded(meta,"],\"notes\":"+std::to_string(p.total));
            if(p.options.indexed) {
                append_bounded(meta,",\"temporal\":[");append_bounded(meta,p.index);append_bounded(meta,"]");
            }
            append_bounded(meta,"}");
            return meta;
        };
        // The offset tables can favor different spellings. Only the
        // generated temporal array changes, never the source skeleton.
        auto envelope=[&](S raw){
            S trial;
            if(!p.plain_index.empty() && p.index.size()<=Impl::trial_index_limit &&
               p.plain_index!=p.index && raw.size()<=(1u<<20)){
                trial=raw;
                // The temporal array is the final field, followed by ]}.
                trial.replace(raw.size()-2-p.index.size(),p.index.size(),p.plain_index);
            }
            auto best=flat_manifest(std::move(raw),p.options);
            if(!trial.empty()){
                auto other=flat_manifest(std::move(trial),p.options);
                if(other.bytes.size()<best.bytes.size()){
                    other.plain_bounds=true;
                    return other;
                }
            }
            return best;
        };
        auto meta=metadata(p.offsets);
        const auto base_size=meta.size();
        auto stored=envelope(std::move(meta));
        if(p.choice){
            auto& choice=*p.choice;
            auto selected=FlatLayout::refined;
            U best_cost=stored.bytes.size();
            auto consider=[&](FlatLayout layout,const S& table,U extra){
                if(table.empty())return;
                if(choice.paired && restore_prior(layout,choice.last))
                    extra+=choice.last_prior.size()-choice.last.size();
                if(extra>=best_cost || table==p.offsets ||
                   table.size()-p.offsets.size()>limits::manifest_bytes()-base_size)return;
                auto original=envelope(metadata(table));
                // Preserve the previous tie rules. A mixed layout must win outright.
                const auto budget=best_cost-extra;
                const bool independent=!choice.last_prior.empty() && !choice.paired;
                const bool prefer_original=original.plain_bounds!=stored.plain_bounds?
                    !original.plain_bounds:!independent;
                if(original.bytes.size()<budget ||
                   (original.bytes.size()==budget && layout==FlatLayout::prior && prefer_original)){
                    best_cost=extra+original.bytes.size();
                    stored=std::move(original);
                    selected=layout;
                }
            };
            consider(FlatLayout::prior,choice.prior_offsets,choice.tail.prior_bytes-choice.tail.refined_bytes);
            consider(FlatLayout::original_time,choice.mixed_offsets,choice.tail.time_saved);
            consider(FlatLayout::original_short_time,choice.short_offsets,choice.tail.short_saved);
            if(choice.paired && restore_prior(selected,choice.last))choice.last=std::move(choice.last_prior);
            choice.tail.emit(selected,[&](V bytes){p.write(bytes);});
            p.write(choice.last);
            p.choice.reset();
        }
        auto& footer=stored.tag;
        auto offset=p.position;p.write(stored.bytes);
        le(footer,offset,8);le(footer,stored.bytes.size(),8);footer+=hash(stored.bytes);
        p.write(footer);p.out.flush();check(bool(p.out),"archive flush failed");
        p.finished=true;return p.total;
    } catch(...) {p.failed=true;throw;}
}
EditResult write_edited_archive(Reader& reader,std::ostream& out,const std::vector<EditOperation>& plan,WriterOptions options){
    check(plan.size()<=100000,"too many edit operations");
    const auto source=reader.declared_notes(),limit=options.max_notes;
    check(source<=limit,"source exceeds note budget");
    using Kind=EditOperation::Kind;
    struct At { std::vector<const EditOperation*> inserts;const EditOperation* change=nullptr; };
    std::map<U,At> operations;
    U added=0,removed=0;std::size_t charged=0;
    for(const auto& op:plan){
        check(op.index<=source && (op.kind==Kind::insert || op.index<source),"edit ordinal out of range");
        check(op.kind==Kind::insert || op.kind==Kind::replace || op.kind==Kind::erase,"invalid edit kind");
        if(op.kind!=Kind::erase){
            check(op.section<reader.sections() && reader.section_has_notes(op.section),"invalid edit section");
            check(!op.note.empty() && op.note.size()<=max_note && op.note.size()+8<=max_block-charged,"edit payload limit");
            charged+=op.note.size()+8;validate_note_json(op.note);
        }
        auto& at=operations[op.index];
        if(op.kind==Kind::insert){at.inserts.push_back(&op);++added;}
        else{check(!at.change,"multiple destructive edits at one ordinal");at.change=&op;if(op.kind==Kind::erase)++removed;}
    }
    check(removed<=source && added<=limit-(source-removed),"edited note budget exceeded");
    const U expected=source-removed+added;
    options.indexed=reader.indexed();options.page_rows=reader.directory_page_rows();
    options.section_rows=reader.section_page_rows();options.compact_blocks=reader.revision()>=4;
    options.models.reset();options.workers=1;options.adaptive_blocks=false;
    options.directory_groups=reader.directory_group_width();
    if(reader.base_revision()==5 || reader.base_revision()==7)options.models=std::make_shared<const ModelBank>(reader.model_bank());
    reader.validate_sections();
    Writer writer(out,options);auto& w=*writer.impl_;
    EditResult result;result.source_notes=source;
    std::unique_ptr<EVP_MD_CTX,decltype(&EVP_MD_CTX_free)> digest(EVP_MD_CTX_new(),EVP_MD_CTX_free);
    check(digest && EVP_DigestInit_ex(digest.get(),EVP_sha256(),nullptr)==1,"edit digest init failed");
    auto accept=[&](std::uint32_t section,V note){
        check((!w.total || section>=w.previous) && w.total<expected,"edited order or count mismatch");
        S header;le(header,section);le(header,note.size());
        check(EVP_DigestUpdate(digest.get(),header.data(),header.size())==1 &&
              EVP_DigestUpdate(digest.get(),note.data(),note.size())==1,"edit digest update failed");
        ++w.total;w.previous=section;
    };
    S pending;U pending_rows=0;
    auto flush=[&](){
        if(!pending_rows)return;
        w.publish(encode(std::move(pending),pending_rows,options));pending.clear();pending_rows=0;++result.new_blocks;
    };
    auto append=[&](std::uint32_t section,V note){
        accept(section,note);
        if(!pending.empty() && pending.size()+8+note.size()>options.block_size)flush();
        check(pending.size()+8+note.size()<=max_block,"edited block exceeds limit");
        le(pending,section);le(pending,note.size());pending.append(note);++pending_rows;
    };
    auto insert=[&](const At& at){for(auto op:at.inserts)append(op->section,op->note);};
    U ordinal=0;std::uint32_t previous=0;
    for(std::size_t id=0;id<reader.blocks();++id){
        const auto first=ordinal;S raw;
        auto count=reader.visit_block(id,[&](const NoteRecord& n){
            check(ordinal<source && (!ordinal || n.section>=previous),"invalid source count or order");
            ++ordinal;previous=n.section;le(raw,n.section);le(raw,n.json.size());raw.append(n.json);
        },source-ordinal);
        check(count==ordinal-first,"source block count mismatch");
        std::array<S,3> bounds{};
        if(reader.indexed()){
            bounds=reader.block_bounds(id);
            if(reader.revision()==2)compare_temporal_bounds(bounds,temporal_bounds(raw));
        }
        auto it=operations.lower_bound(first);
        bool touched=it!=operations.end() && it->first<ordinal;
        auto integer=[&](std::size_t at){U value=0;check(at<=raw.size() && raw.size()-at>=4,"invalid raw record");
            for(unsigned j=0;j<4;++j)value|=U(static_cast<unsigned char>(raw[at+j]))<<(8*j);return value;};
        std::size_t pos=0;
        for(U j=first;j<ordinal;++j){
            auto section=static_cast<std::uint32_t>(integer(pos));auto n=integer(pos+4);pos+=8;
            check(n<=raw.size()-pos,"invalid raw extent");V note=V(raw).substr(pos,static_cast<std::size_t>(n));pos+=static_cast<std::size_t>(n);
            if(!touched){accept(section,note);continue;}
            auto edit=operations.find(j);
            if(edit==operations.end()){append(section,note);continue;}
            insert(edit->second);
            auto change=edit->second.change;
            if(!change)append(section,note);
            else if(change->kind==Kind::replace)append(change->section,change->note);
            operations.erase(edit);
        }
        check(pos==raw.size(),"raw block extent mismatch");
        if(touched){flush();++result.rewritten_source_blocks;}
        else{w.publish(Result{reader.physical_block_bytes(id),std::move(bounds)});++result.copied_blocks;}
    }
    check(ordinal==source,"source total mismatch");
    if(auto it=operations.find(source);it!=operations.end()){check(!it->second.change,"invalid final edit");insert(it->second);operations.erase(it);}
    flush();check(operations.empty() && w.total==expected,"unconsumed edits or count mismatch");
    if(w.section_spool){
        U left=reader.sections();
        for(U i=0;i<reader.section_pages();++i){
            auto page=reader.stored_section_page(i);auto n=std::min<U>(left,reader.section_page_rows());
            w.section_spool->append_stored(page.bytes,page.raw_size,n);left-=n;
        }
        check(!left,"section page count mismatch");
    }
    result.actual_notes=writer.finish(reader.chart_json());unsigned len=0;
    check(EVP_DigestFinal_ex(digest.get(),result.record_sha256.data(),&len)==1 && len==32,"edit digest final failed");
    return result;
}

void write_grouped_archive(Reader& reader,const std::filesystem::path& source,std::ostream& out,std::size_t width){
    const auto base=reader.base_revision();
    check(base>=4 && base<=7 && (width==0 || width==16 || width==64 || width==256),"invalid group layout");
    U position=0;
    auto write=[&](V data){
        check(data.size()<=std::numeric_limits<U>::max()-position,"archive offset overflow");
        out.write(data.data(),static_cast<std::streamsize>(data.size()));check(bool(out),"archive write failed");position+=data.size();
    };
    S header="GHX1";le(header,width?8:base);write(header);
    std::ifstream in(source,std::ios::binary);check(bool(in),"cannot open source");
    in.seekg(8);U left=reader.directory_offset()-8;std::array<char,65536> buf{};
    while(left){auto n=static_cast<std::size_t>(std::min<U>(left,buf.size()));in.read(buf.data(),static_cast<std::streamsize>(n));check(bool(in),"source prefix truncated");write(V(buf.data(),n));left-=n;}
    U directory=position;
    auto get=[](V v,unsigned at,unsigned n){U x=0;for(unsigned i=0;i<n;++i)x|=U(static_cast<unsigned char>(v[at+i]))<<(8*i);return x;};
    std::unique_ptr<EVP_MD_CTX,decltype(&EVP_MD_CTX_free)> ctx(EVP_MD_CTX_new(),EVP_MD_CTX_free);
    check(ctx && EVP_DigestInit_ex(ctx.get(),EVP_sha256(),nullptr)==1,"directory hash init failed");
    auto entry_write=[&](V data){check(EVP_DigestUpdate(ctx.get(),data.data(),data.size())==1,"directory hash failed");write(data);};
    if(!width){
        for(std::size_t i=0;i<reader.directory_pages();++i)entry_write(reader.directory_entry(i));
    }else{
        Spool body;auto pages=reader.directory_pages();
        U groups=pages/width+(pages%width!=0);check(groups<=std::numeric_limits<U>::max()/48,"group table overflow");
        U offset=groups*48;
        for(std::size_t i=0;i<pages;){
            auto count=std::min(width,pages-i);S raw;U previous=0,next=0;
            for(std::size_t j=0;j<count;++j){
                auto row=reader.directory_entry(i+j);
                auto pos=get(row,0,8),first=get(row,8,8),stored=get(row,16,4),size=get(row,20,4);
                if(!j){var(raw,pos);next=pos;}
                check(pos==next && first>previous && stored>0 && stored<=size && size<=max_block && stored<=std::numeric_limits<U>::max()-next,"invalid page entry");
                var(raw,first-previous);var(raw,stored);var(raw,size-stored);raw.append(row,24,32);
                previous=first;next+=stored;
            }
            auto packed=compress_manifest(raw,0);const auto& data=packed.empty()?raw:packed;
            S entry;le(entry,offset,8);le(entry,data.size());le(entry,raw.size());entry+=hash(data);
            entry_write(entry);body.write(data);check(data.size()<=std::numeric_limits<U>::max()-offset,"group extent overflow");offset+=data.size();i+=count;
        }
        body.rewind();while(auto n=body.read(buf.data(),buf.size()))write(V(buf.data(),n));
        check(position-directory==offset,"group extent mismatch");
    }
    std::array<unsigned char,32> bytes{};unsigned len=0;check(EVP_DigestFinal_ex(ctx.get(),bytes.data(),&len)==1 && len==32,"directory hash failed");
    S hex;constexpr char alphabet[]="0123456789abcdef";for(auto b:bytes){hex+=alphabet[b>>4];hex+=alphabet[b&15];}
    // block_end is unchanged; derive it from the first page offset or the empty prefix.
    U end=reader.directory_pages()?get(reader.directory_entry(0),0,8):8;
    S meta="{\"chart\":";append_bounded(meta,reader.chart_json());
    append_bounded(meta,",\"notes\":"+std::to_string(reader.declared_notes())+",\"blocks\":"+std::to_string(reader.blocks())+
        ",\"page_rows\":"+std::to_string(reader.directory_page_rows())+",\"block_end\":"+std::to_string(end)+
        ",\"directory\":"+std::to_string(directory)+",\"directory_sha256\":\""+hex+"\",\"indexed\":"+(reader.indexed()?"true":"false"));
    if(base==5 || base==7){
        append_bounded(meta,",\"models\":[");
        const auto& models=reader.model_bank();
        for(unsigned i=0;i<5;++i){
            if(i)append_bounded(meta,",");append_bounded(meta,"[");
            for(unsigned j=0;j<256;++j){if(j)append_bounded(meta,",");append_bounded(meta,std::to_string(models[i][j]));}
            append_bounded(meta,"]");
        }
        append_bounded(meta,"]");
    }
    if(base>=6){
        SectionSpool sections(reader.section_page_rows());U remaining=reader.sections();
        for(U i=0;i<reader.section_pages();++i){auto page=reader.stored_section_page(i);auto n=std::min<U>(remaining,reader.section_page_rows());sections.append_stored(page.bytes,page.raw_size,n);remaining-=n;}
        check(!remaining,"section count mismatch");append_bounded(meta,sections.finish(position,write));
    }
    if(width)append_bounded(meta,",\"base_revision\":"+std::to_string(base)+",\"directory_groups\":"+std::to_string(width));
    append_bounded(meta,"}");S root(1,char(0));le(root,meta.size(),8);auto packed=compress_manifest(meta,0);
    if(!packed.empty()){root[0]=1;root+=packed;}else root+=meta;
    U offset=position;write(root);S footer="GHP";footer.push_back(char('0'+(width?8:base)));
    le(footer,offset,8);le(footer,root.size(),8);footer+=hash(root);write(footer);out.flush();check(bool(out),"archive flush failed");
}

}
