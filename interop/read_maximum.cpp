// Reference decoder for trusted local test inputs. No engine code is bundled.
#include "ghx_cm.hpp"
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>
#include <cstdint>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

namespace cm = gh::cm;
using cm::Part;

int main(int argc, char** argv) try {
#ifdef _WIN32
    _setmode(_fileno(stdin), _O_BINARY);
    _setmode(_fileno(stdout), _O_BINARY);
#endif
    if (argc != 2) throw std::runtime_error("expected sections or array count");
    std::string payload;
    char buffer[65536];
    while (std::cin.read(buffer, sizeof buffer) || std::cin.gcount()) {
        payload.append(buffer, std::cin.gcount());
        if (payload.size() > (64u<<20)) throw std::runtime_error("payload limit");
    }
    cm::ChartReader r(payload, cm::Form::blocks);
    gh::Count notes;
    uint64_t cells;
    r.counts(notes, cells);
    if (cells > 1000000 || !notes.fits64() || notes.sat64() > (1ULL<<44))
        throw std::runtime_error("reference work limit");
    std::string data;
    for (auto p : {Part::song, Part::stage, Part::sections, Part::events, Part::chart, Part::types}) {
        r.part(p, data, 8u<<20);
        if (p == Part::sections && std::string(argv[1]) == "sections") {
            std::cout << data;
            return 0;
        }
    }
    auto arrays = std::stoull(argv[1]);
    if (arrays > 1000000) throw std::runtime_error("array limit");
    r.kinds(65536);
    auto rows = r.rows(arrays, cells);
    uint64_t seen = 0, total = 0;
    std::vector<cm::Place> places;
    for (uint64_t i=0; i<rows; ++i) {
        uint64_t key, array;
        r.row(key, array, places);
        if (array >= arrays || places.empty()) throw std::runtime_error("invalid row");
        for (const auto& place : places) {
            if (++seen > cells || !place.n.fits64() || !place.n.sat64() ||
                place.n.sat64() > notes.sat64()-total)
                throw std::runtime_error("invalid place");
            total += place.n.sat64();
        }
    }
    r.finish();
    if (total != notes.sat64() || seen != cells) throw std::runtime_error("total mismatch");
    std::cout << total << ' ' << seen << ' ' << rows << '\n';
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
