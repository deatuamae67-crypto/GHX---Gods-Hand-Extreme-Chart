// Optional test adapter. Link against a separate God's Hand source checkout.
#include "ghx_cm.hpp"
#include <iostream>
#include <stdexcept>
#include <vector>
#include <string>
#include <cstdint>

namespace cm = gh::cm;
using cm::Part;

static void metadata(cm::ChartWriter& w) {
    w.part(Part::song, R"({"song":"probe","bpm":120})");
    w.part(Part::stage, "{}");
    w.part(Part::sections, R"([{"sectionNotes":[{"__gh_stream":0}]}])");
    w.part(Part::events, "", false);
    w.part(Part::chart, "", false);
    w.part(Part::types, "[]");
}

int main() try {
    constexpr uint64_t B = cm::kBlockNotes;
    for (uint64_t size : {uint64_t(1), B-1, B, B+1, 3*B+7, 65536*B}) {
        cm::ChartWriter w;
        w.counts(gh::Count(size), 1);
        metadata(w);
        std::string channels(8, 0);
        channels[0] = 1;
        w.kinds(channels);
        w.rows(std::string({1,1,0}), 1, {125.0});
        cm::Place p{0, gh::Count(size)};
        w.row(&p, 1);
        const auto bytes = w.finish();
        cm::ChartReader r(bytes, cm::Form::blocks);
        gh::Count notes;
        uint64_t cells = 0;
        r.counts(notes, cells);
        std::string tmp;
        for (auto part : {Part::song, Part::stage, Part::sections, Part::events,
                          Part::chart, Part::types})
            r.part(part, tmp, 4096);
        if (notes != p.n || cells != 1 || r.kinds(1) != channels || r.rows(1,1) != 1)
            throw std::runtime_error("header or channel mismatch");
        uint64_t key, array;
        std::vector<cm::Place> places;
        r.row(key, array, places);
        r.finish();
        if (key || array || places.size()!=1 || places[0].ch || places[0].n != p.n)
            throw std::runtime_error("row mismatch");
        const char* hex = "0123456789abcdef";
        std::cout << size << ' ';
        for (unsigned char c : bytes) std::cout << hex[c>>4] << hex[c&15];
        std::cout << '\n';
    }
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
