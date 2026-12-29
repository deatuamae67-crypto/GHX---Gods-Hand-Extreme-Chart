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

## Experimental GXT2 native reader

Read the stored GXNOTES1.gxt member directly. The reader accepts all
eight current entropy tags and fixed, compact or Elias-Fano directories.
The optional ghx_split_native_trial.export_native helper verifies each
block and rebuilds the adaptive directory without recompressing payloads.
Use distinct seekable streams and a disposable output until success.
This does not convert Maximum stacks.

Build the Linux cross-check with C++20, zlib and OpenSSL development headers:

    g++ -std=c++20 -Wall -Wextra -Werror -O2 interop/gxt_dump.cpp -o /tmp/gxt -lz -lcrypto
    GHX_GXT_DUMP=/tmp/gxt python -m unittest discover -s tests -p 'test_split_native_trial.py'

Pass the immutable member bytes and a note budget to ghx_trial::Notes.
The caller owns the bytes throughout the reader lifetime. Use one reader
per thread. count() reads the directory count in words minus the marker,
divided by five. at(i) validates touched blocks and returns time bits,
lane, duration bits, section and type ID. Read every record before
claiming complete verification. The SHA-256 directory detects accidental
corruption but does not authenticate the file. The caller must validate
metadata references. The console tool is a Linux test harness, not a player.

Two 512-note synthetic inputs (256 notes per block) were read back
field-for-field. For Note(i*125,i%4,0,i//16,0), i in [0,512), the member
remains 934 bytes (previous native export 959). For 512 explicit
Note(1,2,3,4,5) entries it remains 303 bytes (previous export 330).
These measurements exclude the outer ZIP and metadata.

## Whole-bundle C++20 adapter

Compile with an authorised external God's Hand source checkout. The adapter
uses the engine's json::Document and does not bundle engine sources.

    SRC=/path/to/engine/src
    g++ -std=c++20 -O2 -Wall -Wextra -Werror -I"$SRC" interop/gxt_bundle_check.cpp "$SRC/json.cpp" -lz -lcrypto -o /tmp/bundle
    GHX_BUNDLE_CHECK=/tmp/bundle python -m unittest discover -s tests -p test_split_bundle_native.py

Tested on Linux against engine 1c239465bc497c93165ed620b3c09d9b24672093.
The tests skip without GHX_BUNDLE_CHECK. The harness limits archives to
64 MiB and one million notes. It verifies all rows before printing in
reverse order to exercise indexed access.

Construct ghx_trial::Bundle with immutable archive bytes and caller-defined
note and archive limits. Keep the underlying storage alive and unchanged.
Use one instance per thread. metadata() retains the exact original JSON
bytes. at(i) checks the zero-based section and the type ID (zero is default).
Call verify() before trusting all records. Opening checks CRCs, so it scans
the stored note member even when only one note will be used.

Only the contiguous ZIP layout emitted by write_bundle is targeted.
No split archives, comments, data descriptors or ZIP64 central directories.
The local ZIP64 size field for the stored note member is accepted.
Metadata is capped at 8 MiB uncompressed. The archive must fit in a
32-bit byte length. This is a reader for explicit GXT2 notes, not a
conversion of Maximum stacks or a gameplay scheduler.

## Experimental playback cursor

Playback<Bundle> borrows a bundle. max_entries limits the initial scan.
For sorted input it stores the final tick of each 256-note page and
binary searches the first matching page, including ties across pages.
One million sorted synthetic records used 31256 bytes of index storage
on Linux x64. This excludes the source, cache and cursor object.
Construction still reads every note. Out-of-order input triggers a
second scan and a sorted index of about 16 bytes per note. The optional
fourth argument max_dense limits this fallback (zero disables it).
Use a deterministic clock converter whose captures outlive the cursor.
This does not make Maximum stacks individually addressable.
Supply a checked conversion from the source time bits to signed clock
ticks. The bundle harness uses unsigned ordering for synthetic tests only.

seek(t) includes all events at t. Call drain(now, budget, callback) with
a monotonic clock between seeks. A false callback leaves the event pending.
Pause stops delivery. The host must freeze its clock during a pause to
avoid catching up on resume. This schedules note starts only. Sustains,
judgement and audio synchronisation remain the host's responsibility.

### Local timeline cache for ordered input

Timeline::build(source, archive_bytes, clock_id, max_entries, decode)
validates the ordered source once and returns a byte vector. Store this
privately alongside the import cache. Timeline::open takes those same
arguments followed by the cached bytes. Pass the exact immutable archive
backing the source and change clock_id whenever the clock conversion changes.
On invalid_argument discard the stale cache and rebuild from the source.
Unordered sources still need the regular Playback constructor.

Reopening hashes all compressed archive bytes and validates the local
directory without decoding every note. This is not constant-time startup.
The 88-byte overhead includes the source and directory digests. The cache
is not authenticated. Never trust a sidecar supplied by a chart author.
The one-million-row synthetic test uses 31,344 bytes on disk and requires
zero source.at calls at reopen. The initial import still scans every note.

## Resident engine profile

Use write_chart(rows, metadata) in gxt_writer.hpp to produce a ZIP named
*.gxt.ghx. The writer emits zlib blocks with a fixed directory, reads back
all fields and returns bytes. It is not the adaptive Python encoder.
Use binary64 millisecond bits for time and duration. Duration must fit
binary32 exactly. Rows must be ordered by section with raw lanes 0..2047
and one-based string type IDs (zero means no type). The directory holds up to 65536 blocks of 65536 words each. ZIP size and available RAM also constrain capacity.

The engine adapter requires song.json (inner song object), sections.json
(array of objects), types.json (string array), and optionally events.json.
Keep notes and sectionNotes absent or empty. Put the stage name in song.json.
Separate chart.json and stage.json are unsupported by this profile.
The adapter passes times and holds to the existing StreamedNotes pipeline.
It does not drive a second audio clock.

    g++ -std=c++20 -I"$SRC" interop/gxt_engine_test.cpp "$SRC/json.cpp" "$SRC/count.cpp" -lz -lcrypto -o /tmp/gxt-engine-test
    /tmp/gxt-engine-test

### Adaptive native matrix

Mode 6 uses zlib over five columns. Keep the leading word and incomplete
tail verbatim. Each group starts with a 32-bit lane mask in the low word
and a lane bank (0..63) in the high word. The least significant mask bit
is the lowest lane in the bank. Subsequent set bits consume one zero slot
each in the lane column. Restart on duplicate or descending lanes, a bank,
time or section change or a block boundary. Time and sustain bits stay
absolute in milliseconds. Section BPM changes remain in the JSON.
The writer keeps mode 0 on ties or larger compressed blocks.
The scale test dropped from 2549578 to 1457388 ZIP bytes on Linux.
Earlier experimental readers need updating before opening mode 6 files.
