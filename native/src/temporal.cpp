#include "ghx/temporal.hpp"
#include "ghx/codec.hpp"
#include <algorithm>
#include <future>
#include <list>
#include <numeric>
#include <stdexcept>
#include <utility>
#include <vector>

namespace ghx {
namespace {
using U=std::uint64_t;
using V=std::string_view;
void check(bool b,const char* msg) { if(!b) throw std::runtime_error(msg); }
bool digit(char c) { return c>='0' && c<='9'; }
bool space(char c) { return c==' ' || c=='\t' || c=='\r' || c=='\n'; }
// Normalized finite decimal: sign, significant digits, decimal point position.
// Compare exactly, without expanding an exponent or converting to float.
struct Time {
    int sign=0;
    std::int64_t point=0;
    std::string digits;
    static Time parse(V s) {
        check(!s.empty() && s.size()<=max_note,"invalid timestamp length");
        Time t; std::size_t p=0; bool neg=s[p]=='-';
        if(neg) ++p;
        check(p<s.size() && digit(s[p]),"invalid timestamp");
        auto start=p;
        while(p<s.size() && digit(s[p])) ++p;
        check(p-start==1 || s[start]!='0',"invalid leading zero");
        t.point=static_cast<std::int64_t>(p-start);
        t.digits.assign(s.substr(start,p-start));
        if(p<s.size() && s[p]=='.') {
            start=++p; while(p<s.size() && digit(s[p])) ++p;
            check(p>start,"empty decimal fraction");
            t.digits.append(s.substr(start,p-start));
        }
        if(p<s.size() && (s[p]=='e'||s[p]=='E')) {
            ++p; bool negative=false;
            if(p<s.size() && (s[p]=='-'||s[p]=='+')) negative=s[p++]=='-';
            check(p<s.size() && digit(s[p]),"invalid decimal exponent");
            std::int64_t exponent=0;
            while(p<s.size() && digit(s[p])) {
                exponent=exponent*10+(s[p++]-'0');
                check(exponent<=1000000000,"timestamp exponent exceeds index limit");
            }
            t.point+=negative?-exponent:exponent;
        }
        check(p==s.size(),"invalid timestamp suffix");
        auto first=t.digits.find_first_not_of('0');
        if(first==std::string::npos) return {};
        t.point-=static_cast<std::int64_t>(first);
        t.digits.erase(0,first);
        while(t.digits.back()=='0') t.digits.pop_back();
        t.sign=neg?-1:1;
        return t;
    }
    friend bool operator<(const Time& a,const Time& b) {
        if(a.sign!=b.sign) return a.sign<b.sign;
        if(!a.sign) return false;
        int cmp=0;
        if(a.point!=b.point) cmp=a.point<b.point?-1:1;
        else {
            // With trailing zeroes removed, lexicographic order is numeric
            // order for equal decimal-point positions.
            cmp=a.digits.compare(b.digits);
        }
        return a.sign>0?cmp<0:cmp>0;
    }
};
Time timestamp(V json) {
    std::size_t p=0;
    while(p<json.size() && space(json[p])) ++p;
    check(p<json.size() && json[p++]=='[',"invalid note array");
    while(p<json.size() && space(json[p])) ++p;
    auto first=p;
    while(p<json.size() && json[p]!=',' && !space(json[p])) ++p;
    return Time::parse(json.substr(first,p-first));
}
void put32(std::string& s,U n) {
    for(unsigned i=0;i<4;++i) s.push_back(char((n>>(8*i))&255));
}
U get32(V s,std::size_t p) {
    check(p<=s.size() && 4<=s.size()-p,"invalid cached record");
    U n=0; for(unsigned i=0;i<4;++i) n|=U(static_cast<unsigned char>(s[p+i]))<<(8*i);
    return n;
}
using Block=std::shared_ptr<const std::string>;
Block read_block(Reader& reader,std::size_t id,U budget) {
    auto out=std::make_shared<std::string>();
    reader.visit_block(id,[&](const NoteRecord& n) {
        check(out->size()+8+n.json.size()<=max_block,"cached block too large");
        put32(*out,n.section); put32(*out,n.json.size()); out->append(n.json);
    },budget);
    return out;
}
}
struct TemporalReader::Impl {
    struct Bounds { Time min,max; };
    struct Cached { std::size_t id,charge; Block data; };
    std::filesystem::path path;
    StreamingOptions options;
    Reader reader;
    std::vector<Bounds> bounds;
    std::vector<std::size_t> order,prefix_max;
    std::list<Cached> cache;
    StreamingStats stat;
    U total=0;
    Impl(const std::filesystem::path& p,StreamingOptions o):path(p),options(o),reader(p) {
        check(o.workers>=1 && o.workers<=4,"worker count must be 1..4");
        check(reader.declared_notes()<=o.max_notes,"declared note count exceeds index budget");
        auto count=reader.blocks();
        constexpr auto entry=sizeof(Bounds)+2*sizeof(std::size_t);
        check(count<=o.index_bytes/entry,"temporal index exceeds budget");
        bounds.reserve(count); order.reserve(count); prefix_max.reserve(count);
        std::size_t charge=bounds.capacity()*sizeof(Bounds)+
            (order.capacity()+prefix_max.capacity())*sizeof(std::size_t);
        check(charge<=o.index_bytes,"temporal index exceeds budget");
        bool first=true; U previous=0;
        for(std::size_t i=0;i<count;++i) {
            Bounds b; bool empty=true;
            reader.visit_block(i,[&](const NoteRecord& n) {
                check((first || n.section>=previous) && total<reader.declared_notes() &&
                      total<o.max_notes,"invalid global record ordering or count");
                first=false; previous=n.section; ++total;
                auto t=timestamp(n.json);
                if(empty || t<b.min) b.min=t;
                if(empty || b.max<t) b.max=std::move(t);
                empty=false;
            },o.max_notes-total);
            check(!empty,"empty block");
            auto extra=b.min.digits.capacity()+b.max.digits.capacity();
            check(extra<=o.index_bytes-charge,"temporal index exceeds budget");
            charge+=extra; bounds.push_back(std::move(b));
        }
        check(total==reader.declared_notes(),"actual note count mismatch");
        order.resize(count); std::iota(order.begin(),order.end(),std::size_t(0));
        std::sort(order.begin(),order.end(),[&](auto a,auto b) {
            return bounds[a].min<bounds[b].min ||
                (!(bounds[b].min<bounds[a].min) && a<b);
        });
        for(auto id:order) {
            if(prefix_max.empty() || bounds[prefix_max.back()].max<bounds[id].max)
                prefix_max.push_back(id);
            else prefix_max.push_back(prefix_max.back());
        }
    }
    std::vector<std::size_t> candidates(const Time& begin,const Time& end) const {
        check(!(end<begin),"reversed time interval");
        std::vector<std::size_t> ids;
        if(!(begin<end)) return ids;
        auto stop=std::lower_bound(order.begin(),order.end(),end,[&](auto id,const Time& t) {
            return bounds[id].min<t;
        });
        auto i=static_cast<std::size_t>(stop-order.begin());
        while(i) {
            --i;
            if(bounds[prefix_max[i]].max<begin) break;
            auto id=order[i];
            if(!(bounds[id].max<begin)) ids.push_back(id);
        }
        std::sort(ids.begin(),ids.end()); return ids;
    }
    auto find(std::size_t id) {
        return std::find_if(cache.begin(),cache.end(),[&](const Cached& e){return e.id==id;});
    }
    void insert(std::size_t id,Block data) {
        // Charge retained string capacity, cache entry and conservative
        // bookkeeping allowance; this is not a process-wide RSS bound.
        auto charge=data->capacity()+sizeof(Cached)+128;
        if(charge>options.cache_bytes) return;
        auto old=find(id);
        if(old!=cache.end()) { cache.splice(cache.begin(),cache,old); return; }
        while(stat.cached_bytes>options.cache_bytes-charge) {
            stat.cached_bytes-=cache.back().charge; cache.pop_back(); ++stat.evictions;
        }
        cache.push_front({id,charge,std::move(data)}); stat.cached_bytes+=charge;
        stat.cached_blocks=cache.size();
    }
    Block get(std::size_t id) {
        auto it=find(id);
        if(it!=cache.end()) {
            ++stat.hits; cache.splice(cache.begin(),cache,it); return cache.front().data;
        }
        ++stat.misses;
        auto data=read_block(reader,id,options.max_notes); ++stat.decoded_blocks;
        insert(id,data); return data;
    }
};
TemporalReader::TemporalReader(const std::filesystem::path& p,StreamingOptions o)
    :impl_(std::make_unique<Impl>(p,o)) {}
TemporalReader::~TemporalReader()=default;
U TemporalReader::notes() const noexcept { return impl_->total; }
std::size_t TemporalReader::blocks() const noexcept { return impl_->bounds.size(); }
StreamingStats TemporalReader::stats() const noexcept { return impl_->stat; }
void TemporalReader::clear_cache() noexcept {
    impl_->cache.clear(); impl_->stat.cached_bytes=0; impl_->stat.cached_blocks=0;
}
U TemporalReader::query(V start,V stop,const NoteVisitor& visitor,U budget) {
    auto begin=Time::parse(start),end=Time::parse(stop);
    U count=0;
    for(auto id:impl_->candidates(begin,end)) {
        auto block=impl_->get(id); V bytes(*block);
        std::size_t p=0;
        while(p<bytes.size()) {
            auto section=get32(bytes,p),n=get32(bytes,p+4); p+=8;
            check(n<=bytes.size()-p,"invalid cached note");
            auto json=bytes.substr(p,static_cast<std::size_t>(n)); p+=static_cast<std::size_t>(n);
            auto t=timestamp(json);
            if(!(t<begin) && t<end) {
                check(count<budget,"query result exceeds note budget"); ++count;
                if(visitor) visitor(NoteRecord{static_cast<std::uint32_t>(section),json});
            }
        }
    }
    return count;
}
void TemporalReader::prefetch(V start,V stop,std::size_t max_blocks) {
    auto ids=impl_->candidates(Time::parse(start),Time::parse(stop));
    if(!impl_->options.cache_bytes || !max_blocks) return;
    std::vector<std::size_t> work;
    for(auto id:ids) {
        if(impl_->find(id)==impl_->cache.end()) work.push_back(id);
        if(work.size()>=max_blocks) break;
    }
    for(std::size_t i=0;i<work.size();) {
        auto n=std::min<std::size_t>(impl_->options.workers,work.size()-i);
        std::vector<std::future<Block>> jobs; jobs.reserve(n);
        for(std::size_t j=0;j<n;++j) {
            auto path=impl_->path; auto id=work[i+j]; auto budget=impl_->options.max_notes;
            jobs.push_back(std::async(std::launch::async,[path,id,budget] {
                Reader reader(path); return read_block(reader,id,budget);
            }));
        }
        for(std::size_t j=0;j<n;++j) {
            auto data=jobs[j].get(); ++impl_->stat.decoded_blocks;
            impl_->insert(work[i+j],std::move(data));
        }
        i+=n;
    }
}
}
