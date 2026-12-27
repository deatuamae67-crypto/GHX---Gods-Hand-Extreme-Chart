#pragma once
#include <cstdint>
#include <cstring>
#include <string_view>

namespace ghx::detail {
// Short, nonnegative coefficients in ordinary predictive columns. The
// decimal point can move, and trailing zeroes are part of the spelling.
// Other tokens go through the full predictor, including negative zero.
namespace tap_decimal {
using U = std::uint64_t;
constexpr U zeroes = 0x3030303030303030ULL;

// Subtracting the ASCII prefix by XOR leaves 0..9 in every valid byte.
// 0x76 + 9 = 0x7f. The first invalid byte either had its top bit set
// already or sets it in the sum. Earlier valid bytes cannot carry.
inline bool digits(U word) {
    const U field = word ^ zeroes;
    return ((field | (field + 0x7676767676767676ULL)) & 0x8080808080808080ULL) == 0;
}
inline unsigned decimal8(U word) {
    U n = word ^ zeroes;
    n = (n * 10 + (n >> 8)) & 0x00ff00ff00ff00ffULL;
    n = (n * 100 + (n >> 16)) & 0x0000ffff0000ffffULL;
    return unsigned(n) * 10000 + unsigned(n >> 32);
}
inline bool parse(std::string_view text, std::int64_t& value, unsigned& scale) {
#if defined(_WIN32) || (defined(__BYTE_ORDER__) && __BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__)
    // Fifteen significant digits and a decimal point are common on
    // exported charts. Read exactly 16 bytes, with no alignment requirement.
    if (text.size() == 16 && text[0] != '0') {
        unsigned dot = 0;
        if (text[6] == '.') dot = 6;
        else if (text[5] == '.') dot = 5;
        else if (text[7] == '.') dot = 7;
        else if (text[4] == '.') dot = 4;
        else if (text[3] == '.') dot = 3;
        if (dot) {
            U lo, hi;
            std::memcpy(&lo, text.data(), 8);
            std::memcpy(&hi, text.data() + 8, 8);
            // Shift the integer digits over the point and pad on the left.
            const U mask = ~U(0) >> (56 - 8 * dot);
            lo = (lo & ~mask) | (((lo << 8) | '0') & mask);
            if (!digits(lo) || !digits(hi)) return false;
            scale = 15 - dot;
            value = std::int64_t(decimal8(lo)) * 100000000 + decimal8(hi);
            return true;
        }
    }
#endif
    // Eighteen digits always fit the 10^18 coefficient bound.
    if (text.empty() || text.size() > 18 || text[0] < '0' || text[0] > '9' ||
        (text.size() > 1 && text[0] == '0' && text[1] != '.')) return false;
    unsigned places = 0;
    std::int64_t result = 0;
    for (std::size_t i = 0; i < text.size(); ++i) {
        const auto digit = unsigned(text[i] - '0');
        if (digit < 10) result = result * 10 + digit;
        else {
            if (text[i] != '.' || places) return false;
            places = unsigned(text.size() - i - 1);
            if (!places || places > 12) return false;
        }
    }
    value = result;
    scale = places;
    return true;
}
}
}
