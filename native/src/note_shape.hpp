#pragma once
#include <cstddef>
#include <string>
#include <string_view>

namespace ghx::detail {
// Invalid input throws. The result distinguishes the compact note
// recognizer from the general parser for deterministic regression tests.
bool validate_shape(std::string_view);
// Set only by the decoder of the outer block. Generated JSON still needs
// framing, section and count checks. Only the section-zero integer path
// has also checked every frame and can report a nonzero integer_rows.
struct DecodedShape {
    std::size_t integer_rows=0;
    bool generated_json=false;
};
std::string decode_for_reader(unsigned codec,std::string_view data,
                              std::size_t expected,DecodedShape& shape);
}
