#pragma once
#include <cstddef>
#include <array>
#include <string>
#include <string_view>

namespace ghx {
// GHXD v1 zlib dictionary. The terminating NUL is outside the preset.
inline constexpr std::string_view manifest_dictionary =
    R"ghx({"chart":{"song":{"song":"","bpm":120,"speed":1,)ghx"
    R"ghx("player1":"","player2":"","gfVersion":"","stage":"","needsVoices":true,)ghx"
    R"ghx("notes":[{"sectionNotes":[],"mustHitSection":false,"gfSection":false,"altAnim":false,)ghx"
    R"ghx("changeBPM":false,"bpm":120,"sectionBeats":4,"lengthInSteps":16,"typeOfSection":0}],)ghx"
    R"ghx("events":[]}},"blocks":[8],"notes":0,"temporal":[["0","0","0"]]})ghx";
inline constexpr std::size_t max_block = 8u << 20;
inline constexpr std::size_t max_note = 1u << 20;
// Decode an entire bounded block (codec IDs 0–26, 30, 35, 40; codec 27 uses decode_trained). Throws std::runtime_error
// on malformed or unsupported data. No note multiplicity operations.
std::string decode_block(unsigned codec, std::string_view packed, std::size_t expected);
using ModelBank=std::array<std::array<unsigned,256>,5>;
std::string decode_trained(std::string_view packed,std::size_t expected,const ModelBank& models);
}
