#include "ghx/writer.hpp"
#include "ghx/temporal.hpp"
#include "limits.hpp"
#include <openssl/sha.h>
#include <zlib.h>
#include <deque>
#include <future>
#include <limits>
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
};
Result encode(S raw,U rows,WriterOptions options) {
    auto encoded=encode_block(raw,options.profile);
    Result result;
    result.bytes="BLK1";result.bytes.push_back(char(encoded.codec));result.bytes.append(3,'\0');
    le(result.bytes,rows);le(result.bytes,raw.size());le(result.bytes,encoded.payload.size());
    result.bytes+=hash(raw);result.bytes+=encoded.payload;
    if(options.indexed) result.bounds=temporal_bounds(raw);
    return result;
}
// Keep only a smaller compressed envelope; avoid compressBound-sized
// allocations and platform-dependent 32-bit zlib aggregate counters.
S compress_manifest(V raw) {
    if(raw.size()<=4 || raw.size()>0xffffffffULL)return {};
    S result;le(result,raw.size());
    z_stream z{};
    check(deflateInit(&z,9)==Z_OK,"manifest compression init failed");
    struct Cleanup {z_stream* z;~Cleanup(){deflateEnd(z);}} guard{&z};
    std::array<unsigned char,65536> output{};
    std::size_t pos=0;
    for(;;) {
        if(!z.avail_in && pos<raw.size()) {
            auto k=std::min<std::size_t>(1u<<20,raw.size()-pos);
            z.next_in=reinterpret_cast<Bytef*>(const_cast<char*>(raw.data()+pos));
            z.avail_in=static_cast<uInt>(k);pos+=k;
        }
        z.next_out=output.data();z.avail_out=static_cast<uInt>(output.size());
        auto r=deflate(&z,pos==raw.size()?Z_FINISH:Z_NO_FLUSH);
        check(r==Z_OK || r==Z_STREAM_END,"manifest compression failed");
        auto made=output.size()-z.avail_out;
        if(made>=raw.size()-result.size())return {};
        result.append(reinterpret_cast<const char*>(output.data()),made);
        if(r==Z_STREAM_END) {
            check(pos==raw.size() && !z.avail_in,"manifest compression incomplete");
            return result;
        }
    }
}
void append_bounded(S& dst,V value) {
    auto max_meta=limits::manifest_bytes();
    check(dst.size()<=max_meta && value.size()<=max_meta-dst.size(),"manifest exceeds limit");dst.append(value);
}
}
struct Writer::Impl {
    std::ostream& out;
    WriterOptions options;
    S raw;
    U position=0,total=0,rows=0;
    std::uint32_t previous=0;
    bool finished=false,failed=false;
    std::deque<std::future<Result>> pending;
    S offsets,index;
    Impl(std::ostream& o,WriterOptions opts):out(o),options(opts) {
        check(opts.block_size>0 && opts.block_size<=max_block,"invalid block target");
        check(opts.workers>=1 && opts.workers<=4,"workers must be 1..4");
        S header="GHX1";le(header,opts.indexed?2:1);write(header);
    }
    void write(V v) {
        check(v.size()<=std::numeric_limits<U>::max()-position,"archive offset overflow");
        out.write(v.data(),static_cast<std::streamsize>(v.size()));
        check(bool(out),"archive write failed");position+=v.size();
    }
    void publish(Result result) {
        if(!offsets.empty()) append_bounded(offsets,",");
        append_bounded(offsets,std::to_string(position));
        if(options.indexed) {
            if(!index.empty()) append_bounded(index,",");
            append_bounded(index,"[\""+result.bounds[0]+"\",\""+result.bounds[1]+"\",\""+result.bounds[2]+"\"]");
        }
        write(result.bytes);
    }
    void drain() {
        auto result=pending.front().get();pending.pop_front();publish(std::move(result));
    }
    void flush() {
        if(!rows) return;
        auto count=rows;rows=0;
        S data;data.swap(raw);
        if(options.workers==1) publish(encode(std::move(data),count,options));
        else {
            auto opts=options;
            pending.push_back(std::async(std::launch::async,[data=std::move(data),count,opts]() mutable {
                return encode(std::move(data),count,opts);
            }));
            if(pending.size()>=options.workers) drain();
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
        validate_note_json(note);
        if(!p.raw.empty() && p.raw.size()+8+note.size()>p.options.block_size) p.flush();
        check(p.raw.size()+8+note.size()<=max_block,"record exceeds block capacity");
        le(p.raw,section);le(p.raw,note.size());p.raw.append(note);
        ++p.rows;++p.total;p.previous=section;
    } catch(...) {p.failed=true;throw;}
}
U Writer::finish(V skeleton) {
    auto& p=*impl_;
    check(!p.finished && !p.failed,"writer is closed");
    try {
        check(!skeleton.empty() && skeleton.size()<=limits::manifest_bytes(),"invalid skeleton length");
        p.flush();while(!p.pending.empty()) p.drain();
        S meta="{\"chart\":";
        append_bounded(meta,skeleton);
        append_bounded(meta,",\"blocks\":[");append_bounded(meta,p.offsets);
        append_bounded(meta,"],\"notes\":"+std::to_string(p.total));
        if(p.options.indexed) {
            append_bounded(meta,",\"temporal\":[");append_bounded(meta,p.index);append_bounded(meta,"]");
        }
        append_bounded(meta,"}");
        S footer="GHXE";
        if(p.options.compressed_manifest) {
            auto candidate=compress_manifest(meta);
            if(!candidate.empty()) {meta=std::move(candidate);footer="GHXZ";}
        }
        auto offset=p.position;p.write(meta);
        le(footer,offset,8);le(footer,meta.size(),8);footer+=hash(meta);
        p.write(footer);p.out.flush();check(bool(p.out),"archive flush failed");
        p.finished=true;return p.total;
    } catch(...) {p.failed=true;throw;}
}
}
