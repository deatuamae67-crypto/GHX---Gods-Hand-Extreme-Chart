#pragma once
#include <algorithm>
#include <cstdint>
#include <stdexcept>
#include <vector>

namespace ghx_trial {
// Source (e.g. Bundle) must outlive the cursor and remain immutable.
// Decode maps opaque time bits to signed integer ticks in the caller's clock.
// Indexing is eager; no expansion of stacks or reordering of stored records.
template<class Source>
class Playback {
    using U = std::uint64_t;
    using Tick = std::int64_t;
    struct Event { Tick time; U ordinal; };
    Source& source;
    std::vector<Event> index;
    std::size_t next = 0;
    bool paused = false;
public:
    template<class Decode>
    Playback(Source& input, U max_entries, Decode decode) : source(input) {
        const U n = input.count();
        if (n > max_entries || n > index.max_size())
            throw std::length_error("playback index budget exceeded");
        index.reserve(n);
        for (U i=0; i<n; ++i) {
            Tick tick{decode(input.at(i)[0])};
            index.push_back({tick, i});
        }
        auto before=[](Event a, Event b) {
            return a.time < b.time || (a.time == b.time && a.ordinal < b.ordinal);
        };
        if (!std::is_sorted(index.begin(), index.end(), before))
            std::sort(index.begin(), index.end(), before);
    }

    void pause(bool value) { paused=value; }
    void seek(Tick tick) {
        next=std::lower_bound(index.begin(),index.end(),tick,
            [](Event e, Tick t){ return e.time<t; }) - index.begin();
    }
    bool due(Tick now) const {
        return !paused && next<index.size() && index[next].time<=now;
    }
    // Return false from emit for backpressure. Failed events stay pending.
    // The callback must not re-enter or mutate the cursor.
    template<class Emit>
    U drain(Tick now, U budget, Emit emit) {
        U sent=0;
        while (sent<budget && due(now)) {
            const auto e=index[next];
            if (!emit(e.time,e.ordinal,source.at(e.ordinal))) break;
            ++next;
            ++sent;
        }
        return sent;
    }
};
}
