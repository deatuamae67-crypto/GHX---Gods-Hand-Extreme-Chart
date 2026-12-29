#include "gxt_bundle.hpp"
#include <iostream>
#include "gxt_playback.hpp"
#include <bit>

int main() try {
    constexpr size_t limit=64u<<20;
    std::vector<unsigned char> data;
    char c;
    while (std::cin.get(c)) {
        if (data.size()>=limit) return 2;
        data.push_back(static_cast<unsigned char>(c));
    }
    ghx_trial::Bundle chart(data,1000000,limit);
    // Synthetic test clock: all unsigned bit patterns ordered without loss.
    ghx_trial::Playback<ghx_trial::Bundle> cursor(chart,1000000,[](uint64_t t){
        return std::bit_cast<int64_t>(t ^ (uint64_t(1)<<63));
    });
    uint64_t processed=0, last=0, last_id=0;
    while (cursor.due(INT64_MAX)) {
        cursor.drain(INT64_MAX,2,[&](auto, uint64_t id, const auto& row) {
            if (processed && (row[0]<last || (row[0]==last && id<=last_id)))
                throw std::runtime_error("invalid playback order");
            ++processed;
            last=row[0];
            last_id=id;
            return true;
        });
    }
    if (processed!=chart.count()) return 1;
    for (uint64_t i=chart.count();i>0;--i) {
        for (auto field : chart.at(i-1)) std::cout << field << ' ';
        std::cout << '\n';
    }
} catch (const std::exception&) { return 1; }
