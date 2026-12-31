#pragma once
#include <algorithm>
#include <cstdint>
#include <stdexcept>
#include <vector>
#include <functional>
#include <limits>
#include <utility>

namespace ghx_trial {
// Source (e.g. Bundle) must outlive the cursor and remain immutable.
// Decode maps opaque time bits to signed integer ticks in the caller's clock.
// Default indexing is eager; no expansion of stacks or reordering of stored records.
template<class Source>
class Playback {
    using U = std::uint64_t;
    using Tick = std::int64_t;
    struct Event { Tick time; U ordinal; };
    Source& source;
    std::vector<Event> index;
    static constexpr U page=256;
    std::vector<Tick> ends;
    std::function<Tick(U)> decode;
    U n, next=0;
    bool paused=false;
    mutable U cached=UINT64_MAX;
    mutable Tick cached_time=0;

    Tick time_at(U i) const {
        if (!index.empty()) return index[i].time;
        if (cached!=i) {
            cached_time=decode(source.at(i)[0]);
            cached=i;
        }
        return cached_time;
    }
public:
    // Decode must remain deterministic and valid for the cursor lifetime.
    template<class Decode>
    Playback(Source& input, U max_entries, Decode clock,
             U max_dense=UINT64_MAX) : source(input), decode(clock), n(input.count()) {
        if (n>max_entries || n/page+(n%page!=0)>ends.max_size())
            throw std::length_error("playback scan budget exceeded");
        ends.reserve(n/page+(n%page!=0));
        Tick previous=std::numeric_limits<Tick>::min();
        for (U i=0;i<n;++i) {
            Tick tick=decode(source.at(i)[0]);
            if (tick<previous) {
                if (n>max_dense || n>index.max_size())
                    throw std::length_error("unsorted playback index exceeds budget");
                std::vector<Tick>().swap(ends);
                index.reserve(n);
                for (U j=0;j<n;++j) index.push_back({decode(source.at(j)[0]),j});
                std::sort(index.begin(),index.end(),[](Event a, Event b) {
                    return a.time<b.time || (a.time==b.time && a.ordinal<b.ordinal);
                });
                return;
            }
            if ((i+1)%page==0 || i+1==n) ends.push_back(tick);
            previous=tick;
        }
    }

    // Only use with validated page ends from this immutable source and clock.
    struct Indexed {};
    template<class Decode>
    Playback(Indexed, Source& input, U max_entries, Decode clock,
             std::vector<Tick> verified) :
        source(input), ends(std::move(verified)), decode(clock), n(input.count()) {
        if (n>max_entries || ends.size()!=n/page+(n%page!=0) ||
            !std::is_sorted(ends.begin(),ends.end()))
            throw std::invalid_argument("invalid playback page directory");
    }

    const std::vector<Tick>& page_ends() const {
        if (!index.empty()) throw std::logic_error("unordered source has no page directory");
        return ends;
    }

    U index_bytes() const {
        return ends.capacity()*sizeof(Tick)+index.capacity()*sizeof(Event);
    }
    void pause(bool value) { paused=value; }
    void seek(Tick tick) {
        if (!index.empty()) {
            next=std::lower_bound(index.begin(),index.end(),tick,
                [](Event e, Tick t){ return e.time<t; }) - index.begin();
            return;
        }
        auto it=std::lower_bound(ends.begin(),ends.end(),tick);
        if (it==ends.end()) { next=n; return; }
        U lo=U(it-ends.begin())*page, hi=lo+std::min(page,n-lo);
        while (lo<hi) {
            U mid=lo+(hi-lo)/2;
            if (time_at(mid)<tick) lo=mid+1;
            else hi=mid;
        }
        next=lo;
    }
    bool due(Tick now) const {
        return !paused && next<n && time_at(next)<=now;
    }
    // Return false from emit for backpressure. Failed events stay pending.
    // The callback must not re-enter or mutate the cursor.
    template<class Emit>
    U drain(Tick now, U budget, Emit emit) {
        U sent=0;
        while (sent<budget && due(now)) {
            const Event e=index.empty() ? Event{time_at(next),next} : index[next];
            if (!emit(e.time,e.ordinal,source.at(e.ordinal))) break;
            ++next;
            ++sent;
        }
        return sent;
    }
};
}
