# Maximum v4 cross-checks

Use a separate, authorised God's Hand source checkout. Tested with
1c239465bc497c93165ed620b3c09d9b24672093 and GCC in C++20 mode.
No engine sources or chart assets are included. From the GHX root run

    python -m interop.check_maximum /path/to/engine/src

The test builds temporary adapters and generates six single-cell streams and one multi-cell stream.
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

The seventh fixture contains 5,242,892 declared notes in seven cells,
three lanes and three rows across three sections. The middle section is
empty. The native round trip compares each key, section, channel and
place size, plus the optional events and chart metadata. The Python
driver checks the same summary for raw, stored ZIP and deflated ZIP
inputs. It also requires rejection of trailing bytes with a recomputed
CRC. The engine may print a trailing-data diagnostic during this negative
test. A successful driver exits with status zero.

For large trusted inputs, raise the default limits explicitly, for example
`--max-notes 10617916831682878 --timeout 420`. The time limit applies to
each pass. Both readers enforce the note budget. Rebuild the adapter when
updating the Python driver. The statistics distinguish single-note cells,
stacked cells, the largest cell and the number of continuation blocks
(excluding each cell's first block). The native total is summed over
decoded cells. This does not verify each note individually.
