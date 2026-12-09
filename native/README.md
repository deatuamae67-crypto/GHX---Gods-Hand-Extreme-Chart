# GHX native runtime — v0.6

Portable C++17 reader for the GHX1 container (codec IDs 0–15). It does not change the binary format. It is not yet a native compressor or a Gods Hand engine plug-in.

## Build

On Debian/Ubuntu:

~~~sh
sudo apt-get install cmake ninja-build zlib1g-dev libbz2-dev liblzma-dev libzstd-dev libssl-dev rapidjson-dev
cmake -S native -B build/native -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build/native
~~~

On Windows, the CI workflow uses MSYS2 UCRT64 with the corresponding mingw-w64-ucrt-x86_64 packages: gcc, cmake, ninja, zlib, bzip2, xz, zstd, openssl and rapidjson. Run the same CMake commands in the UCRT64 shell. The executable is ghx-native.exe; its runtime DLLs must be available. MSVC/vcpkg builds have not yet been verified.

## CLI

~~~sh
build/native/ghx-native inspect chart.ghx
build/native/ghx-native validate chart.ghx --max-notes 10000000
build/native/ghx-native records chart.ghx > notes.bin
build/native/ghx-native block chart.ghx 0 > first-block.bin
~~~

The records and block commands emit a binary stream of u32 little-endian section, u32 little-endian JSON byte length, and the exact JSON note array bytes. Do not treat it as a new chart format. Discard stdout if a command fails; partial outputs may have been emitted before a later block is found invalid. The inspect command exposes a declared count, not a verified count.

## Library

~~~cpp
#include <ghx/reader.hpp>
#include <iostream>

ghx::Reader reader("song.ghx");
auto count = reader.visit_all([](const ghx::NoteRecord& note) {
    // Each callback is one original note, including exact duplicates.
    // Copy note.json if it must remain alive after this callback.
    std::cout << note.section << ": " << note.json << '\n';
}, 10000000);
~~~

The ghx_native CMake target provides the headers and implementation. Readers are not thread-safe. Each read decodes one bounded block and checks SHA-256, record framing, note structure and count. visit_all checks global count and section ordering; visit_block does not verify other blocks. Streaming callbacks are not transactional. The application must discard their effects on failure or validate before using them. JSON numbers are preserved as their original lexical bytes in emitted records, with no floating-point conversion. Metadata is available as the original manifest JSON.

The native reader enforces uint64 total counts and offsets, the existing 8 MiB block and 64 MiB manifest bounds, a JSON depth limit of 128 and a 4-million-node limit per parse. RapidJSON may reject exceptional numeric or Unicode inputs that the Python reference accepts. No claim is made of arbitrary-precision native counts or identical acceptance of all exceptional Python JSON values. Memory usage includes a parsed manifest, one block, and decoder scratch space; it is not constant in manifest size.

## Conformance

~~~sh
python -m pip install -r requirements-codecs.txt
PYTHONPATH=. python tests/native_conformance.py build/native/ghx-native
~~~

The test script forces every codec ID and compares decoded records byte-for-byte, exercises malformed archives, and tests actual Python encoder output. It does not establish record-list eligibility or performance at extreme scale.

To compare full structural validation against the Python validator (median wall-clock time, including native process start):

~~~sh
python native_benchmark.py build/native/ghx-native chart.ghx --repeats 3
~~~

This benchmark does not include rendering, gameplay, chart compression or temporal seeking. The fixture used in CI is synthetic and has 100,000 explicitly enumerated notes.

Dependencies are linked rather than vendored: zlib, bzip2, liblzma, Zstandard, OpenSSL and RapidJSON. Their own licensing terms apply; review dependencies and notices before redistributing binaries.
