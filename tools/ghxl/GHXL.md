# GHXL0001 experimental transport

A separate experimental profile for loose files named *-layered.ghx. It does not change GHX1. Use Python 3.10+ and zstandard. Run python test_layered.py and python layered.py PATH. Writer.taps takes (delta_ticks, noteData) pairs and Writer.extended takes (ms, noteData, hold_ms, type_id, alt) tuples. The writer emits flat frames. The reader also supports nested lossless frames.

All fields are little endian. Eight ASCII magic bytes GHXL0001 precede a uint32 JSON byte length and UTF-8 manifest. The root holds a types string array and a Psych song with notes sections. Each sectionNotes is a single object in an array with __gh_stream equal to the zero-based section index. No total is declared. Verify an external digest for the complete file since truncation on a block boundary can leave a valid shorter stream.

Blocks through EOF have a packed <HBHId header (section uint16, width uint8, depth uint16, compressed byte size uint32, anchor ms binary64) then one Zstandard frame. Sections are nondecreasing. Each intermediate result is a concatenation of 1–32 complete byte-identical frames. Check every byte before sharing decoding work. No dictionary, repeat field, pointer or note generator. Max 512 levels, 1 MiB per frame output, 600000 aggregate levels. Never expand a full nested chart. Native limits also include 64 GiB cumulative frame decoding work and one million decoded rows after grouping.

Width 1 uses the high five bits for a delta in 1/1024 ms ticks from the preceding time (block starts at anchor). Bit 2 selects the section-relative side and bits 1–0 the lane. A nested block must decode to identical zero-delta taps. Width 16 is flat <dBfBBB (ms, noteData, hold ms, type index starting at 1 or 0 for none, alt, zero). Every decoded entry has a separate ordinal. For random lookup binary search cumulative ends. Peak NPS includes both sides, counts heads only and uses half-open 1000 ms windows.

The engine adapter groups identical entries into Count values for playback. It does not execute individual judgements at astronomical rates. This is an experimental reader, without leaderboard approval. No chart assets are included in the repository.

## Format coverage and statistics

From tools/ghxl with Python 3.10+ and zstandard installed, run
`python chart_stats.py song-layered.ghx mod.zip V3.bin V4.bin V5.bin`.
Run `python test_formats.py` and `python test_layered.py` for synthetic checks.

GHXL0001 supports a loose chart or one matching entry in a ZIP. The Python reader limits the chart to 32 MiB. Within a file it caches up to 4096 verified nested blocks with an 8 MiB compressed key budget. Reuse requires identical depth and compressed bytes. Section and anchor come from the current block. The numbers 2048 and 2585 refer to total count bit lengths, not format revisions.

IUTK FNC1 import is read-only. V3 reads time, lane and count columns. V4 checks varints, stream lengths, CRCs, masks and totals. V5 accepts only the sampled single-page layout with a zero 64-bit extension, page field 1 and 16 trailing zero bytes. Other layouts and CAN are unsupported. Limits are 32 MiB per binary and one million cells. Counted cells remain counts and are not evidence of individually stored notes.

[Exact measurements](measurements.json) use decimal strings for counts. Peak NPS includes both sides in a half-open 1000 ms window. Lanes are raw noteData values. Stored bits per note use chart bytes including headers before any outer ZIP compression, divided by decoded notes. This ratio reflects repeated data and is not the physical record width. No full expansion or leaderboard certification is implied.
