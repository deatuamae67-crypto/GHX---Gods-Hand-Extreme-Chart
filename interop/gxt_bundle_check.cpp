#include "gxt_bundle.hpp"
#include <iostream>

int main() try {
    constexpr size_t limit=64u<<20;
    std::vector<unsigned char> data;
    char c;
    while (std::cin.get(c)) {
        if (data.size()>=limit) return 2;
        data.push_back(static_cast<unsigned char>(c));
    }
    ghx_trial::Bundle chart(data,1000000,limit);
    chart.verify();
    for (uint64_t i=chart.count();i>0;--i) {
        for (auto field : chart.at(i-1)) std::cout << field << ' ';
        std::cout << '\n';
    }
} catch (const std::exception&) { return 1; }
