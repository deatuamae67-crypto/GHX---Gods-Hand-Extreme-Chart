#include "ghx/strict_transport.hpp"
#include <charconv>
#include <csignal>
#include <iostream>
#include <stdexcept>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

static std::uint64_t budget(std::string_view input) {
    std::uint64_t n = 0;
    auto parsed = std::from_chars(input.data(), input.data() + input.size(), n);
    if (parsed.ec != std::errc{} || parsed.ptr != input.data() + input.size() || n > (128u << 20))
        throw std::runtime_error("invalid test byte budget");
    return n;
}

int main(int argc, char** argv) {
    try {
        if (argc != 3 && argc != 7 && argc != 8) throw std::runtime_error("expected two or six budgets and optional mode");
#ifdef _WIN32
        if (_setmode(_fileno(stdin), _O_BINARY) == -1 || _setmode(_fileno(stdout), _O_BINARY) == -1)
            throw std::ios_base::failure("binary standard IO");
#endif
#ifdef SIGPIPE
        if (std::signal(SIGPIPE, SIG_IGN) == SIG_ERR) throw std::ios_base::failure("SIGPIPE");
#endif
        std::cout.exceptions(std::ios::badbit | std::ios::failbit);
        const auto write = [](std::string_view chunk) {
            std::cout.write(chunk.data(), static_cast<std::streamsize>(chunk.size()));
        };
        if (argc == 3) {
            ghx::research::read_v10_transport(std::cin, budget(argv[1]), budget(argv[2]), write);
        } else {
            using namespace ghx::research;
            const V10ProjectionLimits limits{budget(argv[1]), budget(argv[2]), budget(argv[3]),
                budget(argv[4]), static_cast<std::size_t>(budget(argv[5])),
                static_cast<std::size_t>(budget(argv[6]))};
            if (argc == 8) {
                const std::string_view mode = argv[7];
                if (mode == "cache" || mode == "short-cache") {
                    restore_v10_ghx(std::cin, limits, std::cout, mode == "cache" ? 128ull << 20 : 100);
                } else if (mode == "notes" || mode == "small") {
                    auto bounded = limits;
                    if (mode == "small") bounded.record_bytes = 8;
                    auto chart = read_v10_chart(std::cin, bounded,
                        [&](const V10Projection&, const V10ProjectedFrame& frame) { write(frame.records); });
                    write(chart.ordered_sha256);
                } else throw std::runtime_error("invalid mode");
                std::cout.flush();
                return 0;
            }
            const auto result = read_v10_projection(std::cin, limits,
                [&](const V10Projection&, const V10ProjectedFrame& frame) {
                    std::cout << frame.index << ' ' << frame.first << ' ' << frame.rows << ' '
                              << frame.raw_bytes << ' ' << frame.dense << ' ' << frame.filtered.size() << '\n';
                    write(frame.filtered);
                    const auto& ids = frame.ids;
                    std::cout << ids.keys << ' ' << ids.width << ' ' << ids.stride << ' '
                              << ids.ranked << ' ' << ids.packed.size() << '\n';
                    write(ids.packed);
                });
            std::cout << result.notes << ' ' << result.frames << ' ' << result.chart_json.size() << '\n';
            write(result.chart_json);
        }
        std::cout.flush();
        return 0;
    } catch (const std::ios_base::failure& e) {
        std::cerr << "I/O failure: " << e.what() << '\n';
        return 2;
    } catch (const std::runtime_error& e) {
        std::cerr << e.what() << '\n';
        return 1;
    } catch (const std::exception& e) {
        std::cerr << "unexpected exception: " << e.what() << '\n';
        return 2;
    }
}
