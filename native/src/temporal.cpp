#include "ghx/temporal.hpp"
#include "ghx/codec.hpp"
#include "automatic.hpp"
#include <algorithm>
#include <charconv>
#include <future>
#include <list>
#include <map>
#include <optional>
#include <numeric>
#include <mutex>
#include <stdexcept>
#include <utility>
#include <vector>
#include <openssl/sha.h>
#include <openssl/evp.h>
#include <limits>
#include <random>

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
    // Already validated decimal digits without leading zeroes.
    static Time whole(V digits,bool negative=false) {
        if(digits=="0")return {};
        Time value;
        value.point=static_cast<std::int64_t>(digits.size());
        value.sign=negative?-1:1;
        while(digits.back()=='0')digits.remove_suffix(1);
        value.digits.assign(digits);
        return value;
    }
    static Time parse(V s) {
        check(!s.empty() && s.size()<=max_note,"invalid timestamp length");
        Time t; std::size_t p=0; bool neg=s[p]=='-';
        if(neg) ++p;
        check(p<s.size() && digit(s[p]),"invalid timestamp");
        auto start=p;
        while(p<s.size() && digit(s[p])) ++p;
        check(p-start==1 || s[start]!='0',"invalid leading zero");
        if(p==s.size())return whole(s.substr(start),neg);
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
                if(exponent>1000000000)throw TemporalLimit("timestamp exponent exceeds index limit");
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
// Exact bounded decimal addition. Exponents are not expanded until the
// significant-digit span has been checked; no floating point is involved.
Time endpoint(const Time& a,const Time& b) {
    if(b.sign<=0) return a;
    if(!a.sign) return b;
    auto low=std::min(a.point-static_cast<std::int64_t>(a.digits.size()),
                      b.point-static_cast<std::int64_t>(b.digits.size()));
    auto width=std::max(a.point,b.point)-low;
    if(width>4096)throw TemporalLimit("sustain endpoint exceeds exact arithmetic span");
    check(width>0,"invalid sustain width");
    auto align=[&](const Time& x) {
        auto result=std::string(static_cast<std::size_t>(std::max(a.point,b.point)-x.point),'0')+x.digits;
        result.resize(static_cast<std::size_t>(width),'0');
        return result;
    };
    auto x=align(a),y=align(b);
    std::string result(static_cast<std::size_t>(width),'0');
    int sign=1;
    if(a.sign>0) {
        int carry=0;
        for(std::size_t i=x.size();i--;) {
            int v=(x[i]-'0')+(y[i]-'0')+carry;
            result[i]=char('0'+v%10); carry=v/10;
        }
        if(carry) result.insert(result.begin(),char('0'+carry));
    } else {
        if(x>y) { std::swap(x,y); sign=-1; }
        int borrow=0;
        for(std::size_t i=x.size();i--;) {
            int v=(y[i]-'0')-(x[i]-'0')-borrow;
            borrow=v<0; if(borrow) v+=10;
            result[i]=char('0'+v);
        }
    }
    auto first=result.find_first_not_of('0');
    if(first==std::string::npos) return {};
    Time t; t.sign=sign;
    t.point=low+static_cast<std::int64_t>(result.size()-first);
    t.digits=result.substr(first);
    while(t.digits.back()=='0') t.digits.pop_back();
    return t;
}
struct Interval { Time start,end; };
// Two unsigned operands of at most 18 digits sum to at most 19 digits.
// Longer tokens, negatives, exponents and fractions retain exact decimal math.
bool short_integer(V text,U& value) {
    if(text.empty() || text.size()>18 || (text.size()>1 && text.front()=='0'))return false;
    auto stop=text.data()+text.size();
    auto result=std::from_chars(text.data(),stop,value);
    return result.ec==std::errc{} && result.ptr==stop;
}
// For validated, nonnegative fixed-point stamps, the integer part is enough
// to test membership in a half-open interval with integer endpoints.
bool fixed_floor(V text,U& value) {
    if(text.empty() || text.size()>32)return false;
    const auto start=text.data(),stop=start+text.size();
    const auto result=std::from_chars(start,stop,value);
    if(result.ec!=std::errc{} || result.ptr-start>18)return false;
    if(result.ptr==stop)return true;
    return *result.ptr=='.' && result.ptr+1<stop && std::all_of(result.ptr+1,stop,digit);
}
std::pair<V,V> timing_tokens(V json) {
    std::size_t p=0;
    while(p<json.size() && space(json[p])) ++p;
    check(p<json.size() && json[p++]=='[',"invalid note array");
    auto token=[&]() {
        while(p<json.size() && space(json[p])) ++p;
        auto first=p;
        while(p<json.size() && json[p]!=',' && json[p]!=']' && !space(json[p])) ++p;
        auto value=json.substr(first,p-first);
        while(p<json.size() && space(json[p])) ++p;
        return value;
    };
    auto stamp=token();
    check(p<json.size() && json[p++]==',',"invalid note separator");
    token(); // lane already structurally validated
    check(p<json.size() && json[p++]==',',"invalid note separator");
    return {stamp,token()};
}
Interval interval(V stamp,V duration) {
    if(duration=="0"){
        auto t=Time::parse(stamp);
        return {t,t};
    }
    U start,hold;
    if(short_integer(stamp,start) && short_integer(duration,hold)){
        char sum[20];
        auto result=std::to_chars(sum,sum+sizeof sum,start+hold);
        check(result.ec==std::errc{},"invalid integer endpoint");
        return {Time::whole(stamp),Time::whole(V(sum,static_cast<std::size_t>(result.ptr-sum)))};
    }
    auto t=Time::parse(stamp);
    auto sustain=Time::parse(duration);
    return {t,endpoint(t,sustain)};
}
Interval interval(V json) {
    auto fields=timing_tokens(json);
    return interval(fields.first,fields.second);
}
bool equal(const Time& a,const Time& b) { return !(a<b) && !(b<a); }
U get32(V s,std::size_t p) {
    check(p<=s.size() && 4<=s.size()-p,"invalid cached record");
    U n=0; for(unsigned i=0;i<4;++i) n|=U(static_cast<unsigned char>(s[p+i]))<<(8*i);
    return n;
}
struct Bounds { Time min,max,end; };
// Keep exact bounds for small runs of consecutive records in a decoded
// cache entry. Both ordered and unsorted queries retain physical order.
struct RangeGroup {
    static constexpr std::size_t width=128,step=8;
    std::size_t offset,stop,prefix_end;
    Time low,high,end;
    // Relative offsets fit in the 8 MiB block limit. The group start is
    // already known, so only rows 8, 16, ..., 120 need a sample.
    std::array<std::uint32_t,width/step-1> samples{};
    bool same_as_previous=false;
    V next_record(V raw,std::size_t& p,std::size_t row) {
        if(row && row%step==0)samples[row/step-1]=static_cast<std::uint32_t>(p-offset);
        auto size=get32(raw,p+4);p+=8;
        check(size<=raw.size()-p,"invalid cached record length");
        auto note=raw.substr(p,static_cast<std::size_t>(size));
        p+=static_cast<std::size_t>(size);
        return note;
    }
};
struct DecodedBlock {
    std::shared_ptr<const std::string> bytes;
    U rows=0;
    bool ordered=true;
    std::vector<RangeGroup> groups;

    static constexpr auto width=RangeGroup::width;
    static void scan_group(V raw,std::size_t& p,RangeGroup& group) {
        // Accumulate short whole numbers without building three decimal
        // strings per row. Mixed groups merge both kinds of extrema.
        U low=std::numeric_limits<U>::max(),high=0,end=0;
        // For equal integer parts, the fractional digits sort numerically.
        // Trailing zeroes may split ties, which normalize in Time::parse.
        using Tap=std::pair<U,V>;
        Tap first{},last{};
        bool decimal=false;
        for(std::size_t j=0;j<width && p<raw.size();++j){
            auto fields=timing_tokens(group.next_record(raw,p,j));
            U stamp,hold;
            if(short_integer(fields.first,stamp) && short_integer(fields.second,hold)){
                low=std::min(low,stamp);
                high=std::max(high,stamp);
                end=std::max(end,stamp+hold); // each operand has at most 18 digits
                continue;
            }
            if(fields.second=="0" && fixed_floor(fields.first,stamp)){
                const Tap tap{stamp,fields.first};
                if(first.second.empty() || tap<first)first=tap;
                if(last.second.empty() || last<tap)last=tap;
                continue;
            }
            auto t=interval(fields.first,fields.second);
            if(!decimal || t.start<group.low)group.low=t.start;
            if(!decimal || group.high<t.start)group.high=t.start;
            if(!decimal || group.end<t.end)group.end=t.end;
            decimal=true;
        }
        if(!first.second.empty()){
            auto a=Time::parse(first.second),b=Time::parse(last.second);
            if(!decimal || a<group.low)group.low=std::move(a);
            if(!decimal || group.high<b)group.high=b;
            if(!decimal || group.end<b)group.end=std::move(b);
            decimal=true;
        }
        if(low!=std::numeric_limits<U>::max()){
            auto a=Time::whole(std::to_string(low)),b=Time::whole(std::to_string(high));
            auto c=Time::whole(std::to_string(end));
            if(!decimal || a<group.low)group.low=std::move(a);
            if(!decimal || group.high<b)group.high=std::move(b);
            if(!decimal || group.end<c)group.end=std::move(c);
        }
    }
    std::size_t summarize(std::size_t budget,bool allow_short,const Bounds* verified=nullptr) {
        const auto count=static_cast<std::size_t>((rows+width-1)/width);
        // Even a single group provides ordinal samples at rows 8, 16, ...
        // Only add it when it cannot displace another block from the cache.
        if(rows<=RangeGroup::step || (count==1 && !allow_short) || count>budget/sizeof(RangeGroup))return 0;
        std::vector<RangeGroup> result;
        result.reserve(count);
        if(result.capacity()>budget/sizeof(RangeGroup))return 0;
        std::size_t charge=result.capacity()*sizeof(RangeGroup),p=0;
        V raw(*bytes);
        for(std::size_t i=0;i<count;++i){
            RangeGroup group{p,0,i,{},{},{}};
            // Each full group has exactly 128 framed rows. Equal bytes
            // allow reusing extrema and relative offsets across groups.
            const auto prior_size=i?p-result.back().offset:0;
            if(count==1 && verified){
                // This entire block is one group. Only the record offsets
                // are missing after the initial bounds verification.
                group.low=verified->min;
                group.high=verified->max;
                group.end=verified->end;
                for(std::size_t j=0;j<rows;++j)group.next_record(raw,p,j);
            }else if(i && rows-i*width>=width &&
               raw.substr(p,prior_size)==raw.substr(result.back().offset,prior_size)){
                group.low=result.back().low;
                group.high=result.back().high;
                group.end=result.back().end;
                group.samples=result.back().samples;
                group.same_as_previous=true;
                p+=prior_size;
            }else scan_group(raw,p,group);
            group.stop=p;
            if(i){
                if(group.low<result.back().low)ordered=false;
                const auto prior=result.back().prefix_end;
                if(!(result[prior].end<group.end))group.prefix_end=prior;
            }
            for(const auto* t:{&group.low,&group.high,&group.end}){
                if(t->digits.capacity()>budget-charge)return 0;
                charge+=t->digits.capacity();
            }
            result.push_back(std::move(group));
        }
        check(p==raw.size(),"cached row count mismatch");
        groups=std::move(result);
        return charge;
    }
};
using Block=std::shared_ptr<DecodedBlock>;
Block read_block(Reader& reader,std::size_t id,U budget,U* previous=nullptr) {
    auto verified=previous ? reader.validated_block_in_order(id,budget,*previous)
                           : reader.validated_block(id,budget);
    auto out=std::make_shared<DecodedBlock>();
    out->bytes=std::move(verified.bytes);
    out->rows=verified.count;
    return out;
}
}
std::array<std::string,3> temporal_bounds(V raw) {
    Time lo,hi,end; bool empty=true;std::size_t p=0;
    while(p<raw.size()) {
        auto n=get32(raw,p+4);p+=8;
        check(n>0 && n<=max_note && n<=raw.size()-p,"invalid record for temporal bounds");
        auto t=interval(raw.substr(p,static_cast<std::size_t>(n)));p+=static_cast<std::size_t>(n);
        if(empty || t.start<lo) lo=t.start;
        if(empty || hi<t.start) hi=t.start;
        if(empty || end<t.end) end=t.end;
        empty=false;
    }
    check(!empty,"empty block");
    auto spelling=[](const Time& t) {
        if(!t.sign) return std::string("0");
        auto exponent=t.point-static_cast<std::int64_t>(t.digits.size());
        if(exponent < -1000000000 || exponent > 1000000000)throw TemporalLimit("index exponent exceeds limit");
        return (t.sign<0?std::string("-"):std::string())+t.digits+"e"+std::to_string(exponent);
    };
    return {spelling(lo),spelling(hi),spelling(end)};
}
std::string detail::plain_bound(V token) {
    auto t=Time::parse(token);
    if(!t.sign)return "0";
    const auto n=static_cast<std::int64_t>(t.digits.size());
    // Test the full width before adding any zeroes. A valid exponent
    // can be as large as a billion in either direction.
    const auto width=t.point<=0?2-t.point+n:t.point<n?n+1:t.point;
    if(width+(t.sign<0)>static_cast<std::int64_t>(token.size()))return std::string(token);
    if(t.point<=0)t.digits.insert(0,"0."+std::string(static_cast<std::size_t>(-t.point),'0'));
    else if(t.point<n)t.digits.insert(static_cast<std::size_t>(t.point),1,'.');
    else t.digits.append(static_cast<std::size_t>(t.point-n),'0');
    if(t.sign<0)t.digits.insert(0,1,'-');
    return t.digits;
}
void validate_temporal_bounds(const std::array<std::string,3>& b) {
    auto lo=Time::parse(b[0]),hi=Time::parse(b[1]),end=Time::parse(b[2]);
    check(!(hi<lo) && !(end<hi),"invalid embedded temporal bounds");
}
void compare_temporal_bounds(const std::array<std::string,3>& a,const std::array<std::string,3>& b) {
    for(unsigned i=0;i<3;++i)check(equal(Time::parse(a[i]),Time::parse(b[i])),"embedded temporal bounds mismatch");
}
struct TemporalReader::Impl {
    struct Cached { std::size_t id,charge; Block data; };
    std::filesystem::path path;
    StreamingOptions options;
    Reader reader;
    std::vector<Bounds> bounds,page_bounds;
    std::vector<std::size_t> order,prefix_max,prefix_end;
    // Protect the file cursor separately. Never hold the cache lock while
    // doing I/O, waiting for a decode, building summaries or calling a visitor.
    std::mutex reader_mutex,mutex;
    std::map<std::size_t,std::shared_future<Block>> loading;
    std::list<Cached> cache;
    // End positions are immutable after verification. Only the cache
    // iterator is updated, under mutex. A list splice preserves iterators.
    struct Slot { U end; std::list<Cached>::iterator cached; };
    std::vector<Slot> slots;
    std::vector<std::size_t> anchors;
    static constexpr auto stride=DecodedBlock::width;
    StreamingStats stat;
    U total=0;
    bool verified=false,paged=false;
    // Time bounds take priority. Keep a direct directory only if both
    // arrays fit the unused index budget, including allocator capacity.
    void reserve_slots(std::size_t available) {
        const auto count=reader.blocks();
        const auto notes=reader.declared_notes();
        if(!notes || !count || count>available/sizeof(Slot))return;
        if(1+(notes-1)/stride>(available-count*sizeof(Slot))/sizeof(std::size_t))return;
        slots.resize(count,Slot{0,cache.end()});
        trim_slots(available);
    }
    void trim_slots(std::size_t available) {
        if(slots.capacity()>available/sizeof(Slot))std::vector<Slot>().swap(slots);
    }
    void finish_ordinals(std::size_t available) {
        if(slots.empty())return;
        auto used=slots.capacity()*sizeof(Slot);
        const auto count=1+(total-1)/stride;
        if(count<=(available-used)/sizeof(std::size_t)){
            anchors.reserve(static_cast<std::size_t>(count));
            if(anchors.capacity()<=(available-used)/sizeof(std::size_t)){
                std::size_t id=0;
                for(U k=0;k<count;++k){
                    while(slots[id].end<=k*stride)++id;
                    anchors.push_back(id);
                }
                // Defer short summaries until every block is resident. Spending
                // spare bytes earlier could displace a later block from the cache.
                const bool all_resident=cache.size()>1 && cache.size()==slots.size();
                for(auto it=cache.begin();it!=cache.end();++it){
                    slots[it->id].cached=it;
                    if(all_resident && it->data->rows<=stride){
                        const auto spare=options.cache_bytes-stat.cached_bytes;
                        const auto extra=it->data->summarize(spare,true,&bounds[it->id]);
                        it->charge+=extra;
                        stat.cached_bytes+=extra;
                    }
                }
                stat.ordinal_index_bytes=used+anchors.capacity()*sizeof(std::size_t);
                return;
            }
        }
        std::vector<std::size_t>().swap(anchors);
        std::vector<Slot>().swap(slots);
    }
    Impl(const std::filesystem::path& p,StreamingOptions o):path(p),options(o),reader(p) {
        check(o.workers>=1 && o.workers<=4,"worker count must be 1..4");
        check(reader.declared_notes()<=o.max_notes,"declared note count exceeds index budget");
        auto count=reader.blocks();
        paged=reader.revision()>=3;
        if(paged) {
            if(o.trust_embedded_index && reader.indexed())total=reader.declared_notes();
            else {
                // Size the optional page summaries first. The reader checks
                // page syntax on load. The validation below must still verify
                // every bound against the records before publishing either index.
                const auto used=build_page_bounds();
                reserve_slots(o.index_bytes-used);
                if(slots.empty())total=reader.visit_all({},o.max_notes);
                else{
                    reader.validate_sections();
                    U previous=0;
                    for(std::size_t i=0;i<count;++i){
                        total+=reader.validated_block_in_order(i,reader.declared_notes()-total,previous).count;
                        slots[i].end=total;
                    }
                    check(total==reader.declared_notes(),"actual note count mismatch");
                }
                verified=true;
                finish_ordinals(o.index_bytes-used);
            }
            return;
        }
        constexpr auto entry=sizeof(Bounds)+3*sizeof(std::size_t);
        check(count<=o.index_bytes/entry,"temporal index exceeds budget");
        bounds.reserve(count); order.reserve(count); prefix_max.reserve(count); prefix_end.reserve(count);
        std::size_t charge=bounds.capacity()*sizeof(Bounds)+
            (order.capacity()+prefix_max.capacity()+prefix_end.capacity())*sizeof(std::size_t);
        check(charge<=o.index_bytes,"temporal index exceeds budget");
        bool first=true; U previous=0;
        bool fast=o.trust_embedded_index && reader.revision()==2;
        bool warm=reader.revision()==2 && o.cache_bytes!=0;
        if(!fast)reserve_slots(o.index_bytes-charge);
        for(std::size_t i=0;i<count;++i) {
            Bounds b; bool empty=true;
            if(reader.revision()==2) {
                const auto& row=reader.temporal_index()[i];
                b={Time::parse(row[0]),Time::parse(row[1]),Time::parse(row[2])};
                check(!(b.max<b.min) && !(b.end<b.max),"invalid embedded temporal bounds");
            }
            if(!fast && warm) {
                // Keep a bounded prefix of the verified blocks for playback.
                // Carry the last verified section into the next block. Reader
                // checks every row before returning its immutable bytes.
                auto data=read_block(reader,i,reader.declared_notes()-total,&previous);
                const auto cost=prepare(data);
                Bounds actual;
                if(!data->groups.empty()){
                    for(const auto& group:data->groups){
                        if(empty || group.low<actual.min)actual.min=group.low;
                        if(empty || actual.max<group.high)actual.max=group.high;
                        if(empty || actual.end<group.end)actual.end=group.end;
                        empty=false;
                    }
                }else{
                    actual=scan_bounds(*data->bytes);
                }
                check(same(actual,b),"embedded temporal index mismatch");
                b=std::move(actual);
                total+=data->rows;
                first=false;
                if(cost && cost<=o.cache_bytes-stat.cached_bytes)insert(i,data,cost);
                else warm=false;
            }else if(!fast) {
                Bounds actual;
                reader.visit_block(i,[&](const NoteRecord& n) {
                    check((first || n.section>=previous) && total<reader.declared_notes() &&
                          total<o.max_notes,"invalid global record ordering or count");
                    first=false; previous=n.section; ++total;
                    extend(actual,interval(n.json),empty);
                },o.max_notes-total);
                check(!empty,"empty block");
                if(reader.revision()==2) check(same(actual,b),"embedded temporal index mismatch");
                b=std::move(actual);
            }
            auto extra=b.min.digits.capacity()+b.max.digits.capacity()+b.end.digits.capacity();
            check(extra<=o.index_bytes-charge,"temporal index exceeds budget");
            charge+=extra; bounds.push_back(std::move(b));
            trim_slots(o.index_bytes-charge);
            if(!slots.empty())slots[i].end=total;
        }
        if(fast) total=reader.declared_notes();
        else {
            check(total==reader.declared_notes(),"actual note count mismatch");
            verified=true;
            finish_ordinals(o.index_bytes-charge);
        }
        order.resize(count); std::iota(order.begin(),order.end(),std::size_t(0));
        std::sort(order.begin(),order.end(),[&](auto a,auto b) {
            return bounds[a].min<bounds[b].min ||
                (!(bounds[b].min<bounds[a].min) && a<b);
        });
        for(auto id:order) {
            if(prefix_max.empty() || bounds[prefix_max.back()].max<bounds[id].max)
                prefix_max.push_back(id);
            else prefix_max.push_back(prefix_max.back());
            if(prefix_end.empty() || bounds[prefix_end.back()].end<bounds[id].end)
                prefix_end.push_back(id);
            else prefix_end.push_back(prefix_end.back());
        }
    }
    std::size_t build_page_bounds() {
        // Provisional until all indexed blocks pass full verification.
        auto pages=reader.directory_pages(),width=reader.directory_page_rows();
        if(!reader.indexed() || !pages || pages>options.index_bytes/sizeof(Bounds))return 0;
        page_bounds.reserve(pages);
        if(page_bounds.capacity()>options.index_bytes/sizeof(Bounds)) {
            std::vector<Bounds>().swap(page_bounds);return 0;
        }
        auto used=page_bounds.capacity()*sizeof(Bounds);
        for(std::size_t page=0;page<pages;++page) {
            Bounds b;bool first=true;
            auto start=page*width,count=std::min(width,reader.blocks()-start);
            for(std::size_t j=0;j<count;++j) {
                auto row=reader.block_bounds(start+j);
                Bounds next{Time::parse(row[0]),Time::parse(row[1]),Time::parse(row[2])};
                if(first || next.min<b.min)b.min=std::move(next.min);
                if(first || b.max<next.max)b.max=std::move(next.max);
                if(first || b.end<next.end)b.end=std::move(next.end);
                first=false;
            }
            auto remaining=options.index_bytes-used;
            for(const auto* t:{&b.min,&b.max,&b.end}) {
                if(t->digits.capacity()>remaining) {
                    std::vector<Bounds>().swap(page_bounds);return 0;
                }
                remaining-=t->digits.capacity();
            }
            used=options.index_bytes-remaining;
            page_bounds.push_back(std::move(b));
        }
        stat.page_summaries=page_bounds.size();
        return used;
    }
    template<class Visitor>
    void visit_paged_candidates(const Time& begin,const Time& end,QueryMode mode,Visitor visitor) {
        auto width=reader.directory_page_rows();
        for(std::size_t page=0;page<reader.directory_pages();++page) {
            if(!page_bounds.empty()) {
                const auto& b=page_bounds[page];
                if(!(b.min<end) || (mode==QueryMode::overlaps?b.end:b.max)<begin)continue;
            }
            auto start=page*width,count=std::min(width,reader.blocks()-start);
            for(std::size_t j=0;j<count;++j)
                if(paged_candidate(start+j,begin,end,mode) && !visitor(start+j))return;
        }
    }
    static void extend(Bounds& b,const Interval& n,bool& empty) {
        if(empty || n.start<b.min) b.min=n.start;
        if(empty || b.max<n.start) b.max=n.start;
        if(empty || b.end<n.end) b.end=n.end;
        empty=false;
    }
    static bool same(const Bounds& a,const Bounds& b) {
        return equal(a.min,b.min) && equal(a.max,b.max) && equal(a.end,b.end);
    }
    static Bounds scan_bounds(V bytes) {
        Bounds actual; bool empty=true;
        std::size_t p=0;
        while(p<bytes.size()) {
            auto n=get32(bytes,p+4); p+=8;
            check(n<=bytes.size()-p,"invalid cached note");
            extend(actual,interval(bytes.substr(p,static_cast<std::size_t>(n))),empty);
            p+=static_cast<std::size_t>(n);
        }
        check(!empty,"empty block");
        return actual;
    }
    void check_cached(std::size_t id,V bytes) const {
        if(verified || paged) return; // Reader verifies every visited paged block's bounds
        check(same(scan_bounds(bytes),bounds[id]),"embedded temporal index mismatch");
    }
    bool paged_candidate(std::size_t id,const Time& begin,const Time& end,QueryMode mode) {
        if(!reader.indexed())return true;
        std::lock_guard<std::mutex> lock(reader_mutex);
        auto b=reader.block_bounds(id);
        return Time::parse(b[0])<end && !(Time::parse(b[mode==QueryMode::overlaps?2:1])<begin);
    }
    std::vector<std::size_t> candidates(const Time& begin,const Time& end,QueryMode mode) const {
        check(!(end<begin),"reversed time interval");
        std::vector<std::size_t> ids;
        if(!(begin<end)) return ids;
        auto stop=std::lower_bound(order.begin(),order.end(),end,[&](auto id,const Time& t) {
            return bounds[id].min<t;
        });
        auto i=static_cast<std::size_t>(stop-order.begin());
        const auto& prefix=mode==QueryMode::overlaps?prefix_end:prefix_max;
        auto upper=[&](std::size_t id)->const Time& {return mode==QueryMode::overlaps?bounds[id].end:bounds[id].max;};
        while(i) {
            --i;
            if(upper(prefix[i])<begin) break;
            auto id=order[i];
            if(!(upper(id)<begin)) ids.push_back(id);
        }
        std::sort(ids.begin(),ids.end()); return ids;
    }
    auto find(std::size_t id) {
        if(!anchors.empty())return slots[id].cached;
        return std::find_if(cache.begin(),cache.end(),[&](const Cached& e){return e.id==id;});
    }
    bool missing(std::size_t id) {
        std::lock_guard<std::mutex> lock(mutex);
        return find(id)==cache.end();
    }
    std::size_t prepare(const Block& data) const {
        // Charge retained string capacity, cache entry and conservative
        // bookkeeping allowance. In-flight allocations are transient.
        auto charge=data->bytes->capacity()+sizeof(std::string)+sizeof(DecodedBlock)+sizeof(Cached)+128;
        if(charge>options.cache_bytes)return 0;
        return charge+data->summarize(options.cache_bytes-charge,reader.blocks()==1);
    }
    // Only the owner of the in-flight load can publish its result.
    void insert(std::size_t id,const Block& data,std::size_t charge) {
        if(!charge)return;
        cache.push_front({id,charge,data});
        if(!anchors.empty())slots[id].cached=cache.begin();
        while(stat.cached_bytes>options.cache_bytes-charge) {
            if(!anchors.empty())slots[cache.back().id].cached=cache.end();
            stat.cached_bytes-=cache.back().charge; cache.pop_back(); ++stat.evictions;
        }
        stat.cached_bytes+=charge;
        stat.cached_blocks=cache.size();
    }
    Block get(std::size_t id,bool prefetch=false) {
        std::optional<std::promise<Block>> owner;
        std::shared_future<Block> pending;
        {
            std::lock_guard<std::mutex> lock(mutex);
            auto it=find(id);
            if(it!=cache.end()) {
                if(!prefetch){++stat.hits;cache.splice(cache.begin(),cache,it);}
                return it->data;
            }
            if(!prefetch)++stat.misses;
            auto current=loading.find(id);
            if(current!=loading.end())pending=current->second;
            else {
                owner.emplace();
                loading.emplace(id,owner->get_future().share());
            }
        }
        if(!owner)return pending.get();
        try {
            Block data;
            if(prefetch) {
                Reader source(path);
                data=read_block(source,id,options.max_notes);
            } else {
                std::lock_guard<std::mutex> cursor(reader_mutex);
                data=read_block(reader,id,options.max_notes);
            }
            check_cached(id,*data->bytes);
            const auto charge=prepare(data);
            std::lock_guard<std::mutex> lock(mutex);
            insert(id,data,charge);
            ++stat.decoded_blocks;
            owner->set_value(data);
            loading.erase(id);
            return data;
        } catch(...) {
            std::lock_guard<std::mutex> lock(mutex);
            owner->set_exception(std::current_exception());
            loading.erase(id);
            throw;
        }
    }
};
TemporalReader::TemporalReader(const std::filesystem::path& p,StreamingOptions o)
    :impl_(std::make_unique<Impl>(p,o)) {}
TemporalReader::~TemporalReader()=default;
bool TemporalReader::fully_verified() const noexcept { return impl_->verified; }
U TemporalReader::notes() const noexcept { return impl_->total; }
std::size_t TemporalReader::blocks() const noexcept { return impl_->reader.blocks(); }
bool TemporalReader::has_ordinal_index() const noexcept { return !impl_->anchors.empty(); }
void TemporalReader::visit_note(U ordinal,const NoteVisitor& visitor) {
    check(bool(visitor),"ordinal lookup requires a visitor");
    check(ordinal<impl_->total,"note ordinal out of range");
    check(has_ordinal_index(),"ordinal lookup requires full verification and sufficient index budget");
    // All blocks are nonempty. At most stride-1 block boundaries separate
    // the anchor from the requested physical note, even for one-row blocks.
    auto id=impl_->anchors[static_cast<std::size_t>(ordinal/Impl::stride)];
    while(impl_->slots[id].end<=ordinal)++id;
    auto row=ordinal-(id?impl_->slots[id-1].end:0);
    auto block=impl_->get(id);
    check(row<block->rows,"ordinal block count mismatch");
    std::size_t p=0;
    if(!block->groups.empty()){
        const auto& group=block->groups[static_cast<std::size_t>(row/RangeGroup::width)];
        const auto sample=static_cast<std::size_t>(row%RangeGroup::width)/RangeGroup::step;
        p=group.offset+(sample?group.samples[sample-1]:0);
        row%=RangeGroup::step;
    }
    V bytes(*block->bytes);
    for(;;){
        auto n=get32(bytes,p+4);
        check(n<=bytes.size()-p-8,"invalid cached note");
        if(!row){
            visitor(NoteRecord{static_cast<std::uint32_t>(get32(bytes,p)),bytes.substr(p+8,static_cast<std::size_t>(n))});
            return;
        }
        p+=8+static_cast<std::size_t>(n);
        --row;
    }
}
StreamingStats TemporalReader::stats() const noexcept {
    std::lock_guard<std::mutex> lock(impl_->mutex);
    return impl_->stat;
}
void TemporalReader::clear_cache() noexcept {
    std::lock_guard<std::mutex> lock(impl_->mutex);
    if(!impl_->anchors.empty())
        for(const auto& item:impl_->cache)impl_->slots[item.id].cached=impl_->cache.end();
    impl_->cache.clear(); impl_->stat.cached_bytes=0; impl_->stat.cached_blocks=0;
}
U TemporalReader::query(V start,V stop,const NoteVisitor& visitor,U budget,QueryMode mode) {
    auto begin=Time::parse(start),end=Time::parse(stop);
    U count=0,examined=0;
    check(!(end<begin),"reversed time interval");
    if(!(begin<end))return 0;
    U left=0,right=0;
    const bool integers=mode==QueryMode::starts && short_integer(start,left) && short_integer(stop,right);
    auto visit=[&](std::size_t id) {
        // A visitor can evict entries or issue another query. Retain the
        // block, including its summaries, throughout the outer traversal.
        auto block=impl_->get(id);
        V bytes(*block->bytes);
        auto scan=[&](std::size_t p,std::size_t stop,bool all){
            while(p<stop) {
                auto section=get32(bytes,p),n=get32(bytes,p+4); p+=8;
                check(p<=stop && n<=stop-p,"invalid cached note");
                auto json=bytes.substr(p,static_cast<std::size_t>(n)); p+=static_cast<std::size_t>(n);
                ++examined;
                if(!all && mode==QueryMode::starts){
                    // Cached rows have already passed full structural and time
                    // validation. A starts query needs only the first number.
                    V token=json.substr(1,json.find(',')-1);
                    U stamp;
                    if(integers && fixed_floor(token,stamp)){
                        if(stamp<left || stamp>=right)continue;
                    }else{
                        auto t=Time::parse(timing_tokens(json).first);
                        if(t<begin || !(t<end))continue;
                    }
                }else if(!all){
                    auto t=interval(json);
                    if(!(t.start<end) || (t.start<begin && !(mode==QueryMode::overlaps && begin<t.end)))
                        continue;
                }
                check(count<budget,"query result exceeds note budget"); ++count;
                if(visitor) visitor(NoteRecord{static_cast<std::uint32_t>(section),json});
            }
        };
        const auto& groups=block->groups;
        if(groups.empty()){scan(0,bytes.size(),false);return;}
        // Prefix maximum endpoints are monotone even with crossing sustains.
        auto it=std::lower_bound(groups.begin(),groups.end(),begin,
            [&](const RangeGroup& group,const Time& t){return groups[group.prefix_end].end<t;});
        const auto first_group=it;
        U prior_matches=0;
        for(;it!=groups.end();++it){
            if(!(it->low<end)){
                if(block->ordered)break;
                continue;
            }
            if((mode==QueryMode::overlaps?it->end:it->high)<begin)continue;
            const bool all=!(it->low<begin) && it->high<end;
            // Only a count can be shared across byte-identical complete
            // groups. Every visitor still sees each physical occurrence.
            if(!visitor && !all && it!=first_group && it->same_as_previous){
                check(prior_matches<=budget-count,"query result exceeds note budget");
                count+=prior_matches;
            }else if(all && !visitor){
                const auto first=static_cast<U>(it-groups.begin())*DecodedBlock::width;
                const auto rows=std::min<U>(DecodedBlock::width,block->rows-first);
                check(rows<=budget-count,"query result exceeds note budget");
                count+=rows;
            }else{
                const auto before=count;
                scan(it->offset,it->stop,all);
                prior_matches=count-before;
            }
        }
    };
    if(impl_->paged) {
        impl_->visit_paged_candidates(begin,end,mode,[&](std::size_t id){visit(id);return true;});
    } else for(auto id:impl_->candidates(begin,end,mode))visit(id);
    std::lock_guard<std::mutex> lock(impl_->mutex);
    impl_->stat.query_records+=examined;
    return count;
}
void TemporalReader::prefetch(V start,V stop,std::size_t max_blocks,QueryMode mode) {
    auto begin=Time::parse(start),end=Time::parse(stop);
    check(!(end<begin),"reversed time interval");
    if(!(begin<end) || !impl_->options.cache_bytes || !max_blocks) return;
    std::vector<std::size_t> work;
    auto schedule=[&](std::size_t id){
        if(impl_->missing(id))work.push_back(id);
        return work.size()<max_blocks;
    };
    if(impl_->paged) {
        impl_->visit_paged_candidates(begin,end,mode,schedule);
    } else for(auto id:impl_->candidates(begin,end,mode)) {
        if(!schedule(id))break;
    }
    for(std::size_t i=0;i<work.size();) {
        auto n=std::min<std::size_t>(impl_->options.workers,work.size()-i);
        std::vector<std::future<void>> jobs; jobs.reserve(n);
        for(std::size_t j=0;j<n;++j) {
            jobs.push_back(std::async(std::launch::async,[this,id=work[i+j]] {
                impl_->get(id,true);
            }));
        }
        for(auto& job:jobs)job.get();
        i+=n;
    }
}
namespace {
using S=std::string;
constexpr U hierarchy_footer=156;
struct HRef { U offset=0; std::uint32_t size=0; S digest; };
using HBounds=std::array<S,3>;
struct HNode { HBounds bounds; HRef left,right; };
void hput(S& s,U n,unsigned width){for(unsigned j=0;j<width;++j)s.push_back(char((n>>(8*j))&255));}
U hget(V s,std::size_t p,unsigned width){
    check(p<=s.size() && width<=s.size()-p,"truncated hierarchy integer");
    U n=0;for(unsigned j=0;j<width;++j)n|=U(static_cast<unsigned char>(s[p+j]))<<(8*j);return n;
}
S hhash(V data){
    std::array<unsigned char,32> bytes{};
    check(SHA256(reinterpret_cast<const unsigned char*>(data.data()),data.size(),bytes.data())!=nullptr,"hierarchy SHA-256 failed");
    return S(reinterpret_cast<const char*>(bytes.data()),bytes.size());
}
S hread(std::ifstream& in,U pos,std::size_t size){
    check(pos<=U(std::numeric_limits<std::streamoff>::max()),"hierarchy seek overflow");
    in.clear();in.seekg(static_cast<std::streamoff>(pos));
    S out(size,'\0');check(bool(in.read(out.data(),static_cast<std::streamsize>(size))),"hierarchy read failed");return out;
}
S hfile_hash(const std::filesystem::path& path,U extent=0){
    std::ifstream in(path,std::ios::binary);check(bool(in),"cannot open file for fingerprint");
    std::unique_ptr<EVP_MD_CTX,decltype(&EVP_MD_CTX_free)> ctx(EVP_MD_CTX_new(),EVP_MD_CTX_free);
    check(ctx && EVP_DigestInit_ex(ctx.get(),EVP_sha256(),nullptr)==1,"fingerprint init failed");
    std::array<char,65536> buf{};
    U left=extent?extent:std::filesystem::file_size(path);
    while(left){auto n=std::min<U>(left,buf.size());
        check(bool(in.read(buf.data(),static_cast<std::streamsize>(n))),"fingerprint read failed");
        check(EVP_DigestUpdate(ctx.get(),buf.data(),static_cast<std::size_t>(n))==1,"fingerprint update failed");left-=n;}
    std::array<unsigned char,32> bytes{};unsigned n=0;
    check(EVP_DigestFinal_ex(ctx.get(),bytes.data(),&n)==1 && n==32,"fingerprint final failed");
    return S(reinterpret_cast<const char*>(bytes.data()),32);
}
struct HBinding { U size; S footer; };
HBinding hbinding(const std::filesystem::path& path,U extent=0){
    auto physical=std::filesystem::file_size(path);auto size=extent?extent:physical;
    check(size>=60 && size<=physical,"truncated source");
    std::ifstream in(path,std::ios::binary);check(bool(in),"cannot open source");
    return {size,hread(in,size-52,52)};
}
HBounds hmerge(HBounds a,const HBounds& b){
    if(Time::parse(b[0])<Time::parse(a[0]))a[0]=b[0];
    for(unsigned j=1;j<3;++j)if(Time::parse(a[j])<Time::parse(b[j]))a[j]=b[j];
    return a;
}
HBounds hpage(Reader& reader,U page){
    auto start=page*reader.directory_page_rows();
    auto count=std::min<U>(reader.directory_page_rows(),reader.blocks()-start);
    check(count>0,"empty directory page");
    auto bounds=reader.block_bounds(static_cast<std::size_t>(start));
    for(U j=1;j<count;++j)bounds=hmerge(std::move(bounds),reader.block_bounds(static_cast<std::size_t>(start+j)));
    return bounds;
}
void href(S& out,const HRef& r){hput(out,r.offset,8);hput(out,r.size,4);out+=r.digest;}
HRef href(V data,std::size_t p){check(p<=data.size() && data.size()-p>=44,"truncated hierarchy reference");
    return {hget(data,p,8),static_cast<std::uint32_t>(hget(data,p+8,4)),S(data.substr(p+12,32))};}
struct HTreeWriter {
    Reader& reader;std::ostream& out;U position=8;
    std::pair<HRef,HBounds> build(U begin,U end){
        check(begin<end,"empty hierarchy node");
        HBounds bounds;HRef left,right;
        if(end-begin==1)bounds=hpage(reader,begin);
        else{auto mid=begin+(end-begin)/2;auto a=build(begin,mid);auto b=build(mid,end);
            left=std::move(a.first);right=std::move(b.first);bounds=hmerge(std::move(a.second),b.second);}
        S data;
        for(const auto& token:bounds){check(!token.empty() && token.size()<=max_note,"invalid hierarchy token");
            hput(data,token.size(),4);data+=token;}
        if(end-begin>1){href(data,left);href(data,right);}
        check(data.size()<=max_block && data.size()<=std::numeric_limits<U>::max()-position,"hierarchy extent overflow");
        HRef ref{position,static_cast<std::uint32_t>(data.size()),hhash(data)};
        out.write(data.data(),static_cast<std::streamsize>(data.size()));check(bool(out),"hierarchy write failed");
        position+=data.size();return {std::move(ref),std::move(bounds)};
    }
};
struct HTreeReader {
    std::ifstream in;U size=0,pages=0,width=0,node_end=0,base=0;HRef root;S fingerprint;
    HTreeReader(const std::filesystem::path& path,const HBinding& source,Reader& reader,U offset=0,U length=0):in(path,std::ios::binary),base(offset){
        check(bool(in),"cannot open hierarchy");
        auto physical=std::filesystem::file_size(path);
        check(base<=physical,"invalid hierarchy region");
        size=length?length:physical-base;
        check(size<=physical-base && size>=8+hierarchy_footer && hread(in,base,8)==S("GHXI\x01\0\0\0",8),"invalid hierarchy header");
        node_end=size-hierarchy_footer;auto f=hread(in,base+node_end,hierarchy_footer);
        check(V(f).substr(0,4)=="GHIE" && hget(f,4,8)==source.size &&
              V(f).substr(12,52)==source.footer,"hierarchy source binding mismatch");
        fingerprint=f.substr(64,32);pages=hget(f,96,8);width=hget(f,104,8);root=href(f,112);
        check(reader.revision()>=3 && reader.indexed() && pages==reader.directory_pages() &&
              width==reader.directory_page_rows(),"hierarchy layout mismatch");
        if(!pages)check(node_end==8 && root.offset==0 && root.size==0 && root.digest==S(32,'\0'),"invalid empty hierarchy");
        else check(root.offset>=8 && root.offset<=node_end && root.size==node_end-root.offset,"invalid hierarchy root extent");
    }
    HNode node(const HRef& ref,bool internal,U ceiling){
        check(ref.offset>=8 && ref.offset<=ceiling && ref.size>0 && ref.size<=max_block &&
              ref.size<=ceiling-ref.offset,"invalid hierarchy node extent");
        auto data=hread(in,base+ref.offset,ref.size);check(hhash(data)==ref.digest,"hierarchy node hash mismatch");
        HNode result;std::size_t pos=0;
        for(auto& token:result.bounds){
            auto n=hget(data,pos,4);pos+=4;
            check(n>0 && n<=max_note && n<=data.size()-pos,"invalid hierarchy bound");
            token=data.substr(pos,static_cast<std::size_t>(n));pos+=static_cast<std::size_t>(n);
        }
        validate_temporal_bounds(result.bounds);
        if(internal){
            check(data.size()-pos==88,"invalid hierarchy child extent");
            result.left=href(data,pos);result.right=href(data,pos+44);pos+=88;
            check(result.left.offset>=8 && result.left.offset<result.right.offset &&
                  result.right.offset<ref.offset && result.right.size==ref.offset-result.right.offset &&
                  result.left.size<=result.right.offset-result.left.offset,"invalid hierarchy child offsets");
        }
        check(pos==data.size(),"trailing hierarchy bytes");return result;
    }
    std::pair<U,HBounds> verify(const HRef& ref,U begin,U end,U ceiling,Reader& reader){
        auto n=node(ref,end-begin>1,ceiling);
        if(end-begin==1){compare_temporal_bounds(n.bounds,hpage(reader,begin));return {ref.offset,std::move(n.bounds)};}
        auto mid=begin+(end-begin)/2;
        auto a=verify(n.left,begin,mid,n.right.offset,reader);
        auto b=verify(n.right,mid,end,ref.offset,reader);
        check(n.left.offset+n.left.size==b.first,"hierarchy subtree gap");
        compare_temporal_bounds(n.bounds,hmerge(std::move(a.second),b.second));
        return {a.first,std::move(n.bounds)};
    }
};
struct HTemp {
    std::filesystem::path dir;
    explicit HTemp(const std::filesystem::path& target){
        auto parent=target.parent_path();if(parent.empty())parent=".";std::random_device random;
        for(unsigned j=0;j<32;++j){auto p=parent/(".ghxi-"+std::to_string(random())+"-"+std::to_string(random()));
            if(std::filesystem::create_directory(p)){dir=std::move(p);return;}}
        throw std::runtime_error("cannot create hierarchy temporary directory");
    }
    ~HTemp(){std::error_code ec;std::filesystem::remove_all(dir,ec);}
};
bool hcandidate(const HBounds& b,const Time& begin,const Time& end,QueryMode mode){
    return Time::parse(b[0])<end && !(Time::parse(b[mode==QueryMode::overlaps?2:1])<begin);
}
}
void verify_hierarchy(const std::filesystem::path& archive,const std::filesystem::path& index,U budget){
    auto fingerprint=hfile_hash(archive);auto binding=hbinding(archive);
    Reader reader(archive);HTreeReader tree(index,binding,reader);
    check(fingerprint==tree.fingerprint,"hierarchy source fingerprint mismatch");
    reader.visit_all({},budget);
    if(tree.pages)check(tree.verify(tree.root,0,tree.pages,tree.node_end,reader).first==8,"hierarchy leading gap");
    check(hfile_hash(archive)==fingerprint,"source changed during hierarchy verification");
}
void build_hierarchy(const std::filesystem::path& archive,const std::filesystem::path& index,U budget){
    check(!std::filesystem::exists(index),"hierarchy destination exists");
    auto fingerprint=hfile_hash(archive);auto binding=hbinding(archive);
    Reader reader(archive);
    check(reader.revision()>=3 && reader.indexed(),"hierarchy requires indexed paged GHX");
    reader.visit_all({},budget);
    HTemp temp(index);auto path=temp.dir/"index.ghxi";
    {
        std::ofstream out(path,std::ios::binary);check(bool(out),"cannot create hierarchy");
        out.write("GHXI\x01\0\0\0",8);HTreeWriter writer{reader,out};
        HRef root{0,0,S(32,'\0')};
        if(reader.directory_pages())root=writer.build(0,reader.directory_pages()).first;
        S footer="GHIE";hput(footer,binding.size,8);footer+=binding.footer;footer+=fingerprint;
        hput(footer,reader.directory_pages(),8);hput(footer,reader.directory_page_rows(),8);href(footer,root);
        check(footer.size()==hierarchy_footer,"invalid hierarchy footer size");
        out.write(footer.data(),static_cast<std::streamsize>(footer.size()));out.close();check(bool(out),"hierarchy close failed");
    }
    verify_hierarchy(archive,path,budget);
    check(hfile_hash(archive)==fingerprint,"source changed during hierarchy build");
    std::filesystem::create_hard_link(path,index);
}
namespace {
HierarchyStats query_region(const std::filesystem::path& archive,const std::filesystem::path& index,
                            V start,V stop,const NoteVisitor& visitor,U budget,QueryMode mode,
                            U archive_size=0,U index_offset=0,U index_size=0){
    auto begin=Time::parse(start),end=Time::parse(stop);check(!(end<begin),"reversed time interval");
    Reader reader(archive,true,archive_size);HTreeReader tree(index,hbinding(archive,archive_size),reader,index_offset,index_size);
    check(reader.declared_notes()<=budget,"declared note count exceeds budget");
    HierarchyStats stats;
    auto visit=[&](auto&& self,const HRef& ref,U lo,U hi,U ceiling)->void{
        auto n=tree.node(ref,hi-lo>1,ceiling);++stats.nodes;
        if(!hcandidate(n.bounds,begin,end,mode))return;
        if(hi-lo>1){auto mid=lo+(hi-lo)/2;self(self,n.left,lo,mid,n.right.offset);self(self,n.right,mid,hi,ref.offset);return;}
        ++stats.pages;
        auto first=lo*tree.width,count=std::min<U>(tree.width,reader.blocks()-first);
        compare_temporal_bounds(n.bounds,hpage(reader,lo));
        for(U j=0;j<count;++j){
            auto id=static_cast<std::size_t>(first+j);
            if(!hcandidate(reader.block_bounds(id),begin,end,mode))continue;
            ++stats.blocks;
            reader.visit_block(id,[&](const NoteRecord& note){
                auto t=interval(note.json);
                if(t.start<end && (!(t.start<begin) || (mode==QueryMode::overlaps && begin<t.end))){
                    check(stats.notes<budget,"query result exceeds note budget");++stats.notes;
                    if(visitor)visitor(note);
                }
            },budget);
        }
    };
    if(tree.pages && begin<end)visit(visit,tree.root,0,tree.pages,tree.node_end);
    return stats;
}

struct EmbeddedExtent { U archive,index; };
EmbeddedExtent embedded_extent(const std::filesystem::path& path){
    auto size=std::filesystem::file_size(path);check(size>=60+164+24,"truncated embedded archive");
    std::ifstream in(path,std::ios::binary);check(bool(in),"cannot open embedded archive");
    auto trailer=hread(in,size-24,24);
    check(V(trailer).substr(0,4)=="GHXH" && hget(trailer,4,4)==1,"invalid GHXH trailer");
    auto a=hget(trailer,8,8),i=hget(trailer,16,8);
    check(a>=60 && i>=164 && a<=size-24 && i==size-24-a,"invalid embedded extents");
    return {a,i};
}
void hcopy(const std::filesystem::path& source,std::ostream& out,U extent){
    std::ifstream in(source,std::ios::binary);check(bool(in),"cannot open source for copy");
    std::array<char,65536> buf{};
    while(extent){auto n=std::min<U>(extent,buf.size());
        check(bool(in.read(buf.data(),static_cast<std::streamsize>(n))),"source copy read failed");
        out.write(buf.data(),static_cast<std::streamsize>(n));check(bool(out),"source copy write failed");extent-=n;}
}
}
HierarchyStats query_hierarchy(const std::filesystem::path& archive,const std::filesystem::path& index,
                                V start,V stop,const NoteVisitor& visitor,U budget,QueryMode mode){
    return query_region(archive,index,start,stop,visitor,budget,mode);
}
void verify_embedded_hierarchy(const std::filesystem::path& path,U budget){
    auto extent=embedded_extent(path);
    auto fingerprint=hfile_hash(path,extent.archive);
    Reader reader(path,false,extent.archive);
    HTreeReader tree(path,hbinding(path,extent.archive),reader,extent.archive,extent.index);
    check(fingerprint==tree.fingerprint,"embedded source fingerprint mismatch");
    reader.visit_all({},budget);
    if(tree.pages)check(tree.verify(tree.root,0,tree.pages,tree.node_end,reader).first==8,"hierarchy leading gap");
    check(hfile_hash(path,extent.archive)==fingerprint,"embedded archive changed during verification");
}
void embed_hierarchy(const std::filesystem::path& archive,const std::filesystem::path& output,U budget){
    check(!std::filesystem::exists(output),"embedded destination exists");
    HTemp temp(output);auto index=temp.dir/"index.ghxi",candidate=temp.dir/"embedded.ghx";
    build_hierarchy(archive,index,budget);
    auto a=std::filesystem::file_size(archive),i=std::filesystem::file_size(index);
    check(a<=std::numeric_limits<U>::max()-24 && i<=std::numeric_limits<U>::max()-24-a,"embedded extent overflow");
    {
        std::ofstream out(candidate,std::ios::binary);check(bool(out),"cannot create embedded archive");
        hcopy(archive,out,a);hcopy(index,out,i);
        S trailer="GHXH";hput(trailer,1,4);hput(trailer,a,8);hput(trailer,i,8);
        out.write(trailer.data(),static_cast<std::streamsize>(trailer.size()));
        out.close();check(bool(out),"embedded archive close failed");
    }
    verify_embedded_hierarchy(candidate,budget);
    check(hfile_hash(archive)==hfile_hash(candidate,a),"source changed during embedding");
    std::filesystem::create_hard_link(candidate,output);
}
void extract_embedded_archive(const std::filesystem::path& path,const std::filesystem::path& output,U budget){
    check(!std::filesystem::exists(output),"extraction destination exists");
    verify_embedded_hierarchy(path,budget);
    auto extent=embedded_extent(path);auto fingerprint=hfile_hash(path,extent.archive);
    HTemp temp(output);auto candidate=temp.dir/"archive.ghx";
    {
        std::ofstream out(candidate,std::ios::binary);check(bool(out),"cannot create extracted archive");
        hcopy(path,out,extent.archive);out.close();check(bool(out),"extracted archive close failed");
    }
    check(hfile_hash(candidate)==fingerprint,"extracted prefix differs");
    {Reader reader(candidate);reader.visit_all({},budget);}
    std::filesystem::create_hard_link(candidate,output);
}
HierarchyStats query_embedded_hierarchy(const std::filesystem::path& path,V start,V stop,
                                       const NoteVisitor& visitor,U budget,QueryMode mode){
    auto e=embedded_extent(path);
    return query_region(path,path,start,stop,visitor,budget,mode,e.archive,e.archive,e.index);
}

}
