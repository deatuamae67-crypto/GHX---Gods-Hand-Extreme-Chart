# Maximum v4 cross-checks

Use a separate, authorised God's Hand source checkout. Tested with
1c239465bc497c93165ed620b3c09d9b24672093 and GCC in C++20 mode.
No engine sources or chart assets are included. From the GHX root run

    python -m interop.check_maximum /path/to/engine/src

The test builds temporary adapters and generates six single-cell streams.
It checks native round trips, Python header decoding, emitted prefix bytes
before arithmetic termination and a second native pass over all cells.
Output columns give declared notes, payload bytes and compared prefix bytes.

To inspect trusted local v4 input with a GCC-compatible compiler run

    SRC=/path/to/engine/src
    c++ -std=c++20 -O2 -I"$SRC" interop/read_maximum.cpp "$SRC/ghx_cm.cpp" "$SRC/count.cpp" -o /tmp/read_maximum
    python -m interop.read_maximum /tmp/read_maximum chart.ghx

Input may be raw GHXB or a ZIP with one root notes.bin. This diagnostic
buffers up to 64 MiB of member data and uses two native passes. Each
subprocess has a 90 second timeout. Limits include 8 MiB per metadata
part, 65536 channels, one million cells and arrays, and 2^44 notes.
Use only trusted files and binaries. This is not a sandbox.

The engine decodes row and place data. Python independently checks the
envelope and declared totals. Aggregated place sizes cannot establish
individual record provenance, so notes_verified remains false.
