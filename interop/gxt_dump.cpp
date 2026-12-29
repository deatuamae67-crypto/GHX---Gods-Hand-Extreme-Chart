#include "gxt_notes.hpp"
#include <iostream>
#include <iterator>
int main() try {
    std::vector<unsigned char> bytes;
    char c;
    while (std::cin.get(c)) {
        if (bytes.size() >= (64u<<20)) return 2;
        bytes.push_back(static_cast<unsigned char>(c));
    }
    ghx_trial::Notes notes(bytes, 1000000);
    for (uint64_t i=0; i<notes.count(); ++i) {
        for (auto v : notes.at(i)) std::cout << v << ' ';
        std::cout << '\n';
    }
    return 0;
} catch (const std::exception&) { return 1; }
