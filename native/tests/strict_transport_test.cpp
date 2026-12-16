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
        if (argc != 3) throw std::runtime_error("expected wire and projection byte budgets");
#ifdef _WIN32
        if (_setmode(_fileno(stdin), _O_BINARY) == -1 || _setmode(_fileno(stdout), _O_BINARY) == -1)
            throw std::ios_base::failure("binary standard IO");
#endif
#ifdef SIGPIPE
        if (std::signal(SIGPIPE, SIG_IGN) == SIG_ERR) throw std::ios_base::failure("SIGPIPE");
#endif
        std::cout.exceptions(std::ios::badbit | std::ios::failbit);
        ghx::research::read_v10_transport(std::cin, budget(argv[1]), budget(argv[2]),
            [](std::string_view chunk) {
                std::cout.write(chunk.data(), static_cast<std::streamsize>(chunk.size()));
            });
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
