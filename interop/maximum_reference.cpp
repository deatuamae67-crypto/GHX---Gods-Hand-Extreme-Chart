// Optional test adapter. Link against a separate God's Hand source checkout.
#include "ghx_cm.hpp"
#include <iostream>
#include <stdexcept>
#include <vector>
#include <string>
#include <cstdint>

namespace cm = gh::cm;
using cm::Part;

struct Row {
    uint64_t key, section;
    std::vector<cm::Place> places;
};

static void check(const std::vector<Row>& rows, bool multi) {
    const unsigned arrays = multi ? 3 : 1;
    const unsigned lanes = multi ? 3 : 1;
    std::string grid(1 + arrays, 0);
    grid[0] = char(arrays);
    uint64_t total = 0, cells = 0;
    int previous = 0, delta = 0;
    for (const auto& row : rows) {
        ++grid.at(1 + row.section);
        int next = int(row.key) - previous;
        int change = next - delta;
        int code = change >= 0 ? 2 * change : -2 * change - 1;
        if (code > 127) throw std::runtime_error("fixture requires a larger varint");
        grid += char(code);
        previous = int(row.key);
        delta = next;
        for (const auto& p : row.places) {
            total += p.n.sat64();
            ++cells;
        }
    }
    const std::string sections = multi ?
        R"([{"sectionNotes":[{"__gh_stream":0}]},{"sectionNotes":[{"__gh_stream":1}]},{"sectionNotes":[{"__gh_stream":2}]}])" :
        R"([{"sectionNotes":[{"__gh_stream":0}]}])";
    std::string channels(1 + 7 * lanes, 0);
    channels[0] = char(lanes);
    for (unsigned i = 0; i < lanes; ++i) channels[1 + 7*i] = char(i);

    cm::ChartWriter w;
    w.counts(gh::Count(total), cells);
    w.part(Part::song, R"({"song":"probe","bpm":120})");
    w.part(Part::stage, "{}");
    w.part(Part::sections, sections);
    w.part(Part::events, "[]", multi);
    w.part(Part::chart, "{}", multi);
    w.part(Part::types, "[]");
    w.kinds(channels);
    w.rows(grid, arrays, {125.0});
    for (const auto& row : rows) w.row(row.places.data(), row.places.size());
    const auto bytes = w.finish();
    cm::ChartReader r(bytes, cm::Form::blocks);
    gh::Count notes;
    uint64_t actual = 0;
    r.counts(notes, actual);
    std::string tmp;
    for (auto part : {Part::song, Part::stage, Part::sections, Part::events,
                      Part::chart, Part::types}) {
        bool present = r.part(part, tmp, 4096);
        if ((part == Part::sections && tmp != sections) ||
            (part == Part::events && (present != multi || (multi && tmp != "[]"))) ||
            (part == Part::chart && (present != multi || (multi && tmp != "{}"))))
            throw std::runtime_error("metadata mismatch");
    }
    if (notes != gh::Count(total) || actual != cells || r.kinds(lanes) != channels ||
        r.rows(arrays,cells) != rows.size())
        throw std::runtime_error("header or channel mismatch");
    for (const auto& expected : rows) {
        uint64_t key, array;
        std::vector<cm::Place> places;
        r.row(key, array, places);
        if (key != expected.key || array != expected.section || places.size()!=expected.places.size())
            throw std::runtime_error("row mismatch");
        for (size_t i=0; i<places.size(); ++i)
            if (places[i].ch != expected.places[i].ch || places[i].n != expected.places[i].n)
                throw std::runtime_error("cell mismatch");
    }
    r.finish();
    const char* hex = "0123456789abcdef";
    std::cout << total << ' ' << cells << ' ' << rows.size() << ' ' << arrays << ' ';
    for (unsigned char c : bytes) std::cout << hex[c>>4] << hex[c&15];
    std::cout << '\n';
}

int main() try {
    constexpr uint64_t B = cm::kBlockNotes;
    for (uint64_t size : {uint64_t(1), B-1, B, B+1, 3*B+7, 65536*B})
        check({{0,0,{{0,size}}}}, false);
    // Empty middle section, repeated lanes and unequal continuation counts.
    check({{0,0,{{0,1},{2,B+1}}}, {8,0,{{1,B},{2,2*B+3}}},
           {24,2,{{0,7},{1,1},{2,B-1}}}}, true);
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
