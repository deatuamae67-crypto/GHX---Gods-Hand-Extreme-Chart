# GHCM v1 sequential compression experiment

GHCM measures how much a single adaptive stream and shared chord times
can save with one explicit token per note. The file extension is `.ghcm`.
The game reads the indexed `.ghx` produced by **to-ghx**. Keep the original
Psych JSON for independent comparisons and any record submission. This
research transport has no list approval or playback contract.

## Try it

Run from the repository root with Python 3.12. Choose fresh output names
on a filesystem that supports hard links for exclusive publication.

```sh
python chord_stream_research.py pack song.json song.ghcm
python chord_stream_research.py verify song.ghcm --source song.json
python chord_stream_research.py unpack song.ghcm restored.json
python chord_stream_research.py to-ghx song.ghcm playable.ghx --profile max
python benchmark_chord_stream.py song.json
python -m unittest discover -s tests -p test_strict_chord_stream.py
```

By default **pack** encodes two complete files, decodes each and keeps
the smaller one. Ties favor rows. Use `--layout rows` or `--layout chords`
for one pass through the candidate set. Use `--model order0` for the
adaptive field baseline and `--model mix` for the online mixer. The encoder
makes two JSON scans per candidate, with file identity and digest checks.
Keep the source immutable. The SHA-256 covers the entire archive and the
ordered logical records. Verification requires a complete decode.
There is no partial verification, in-place editing or random seek.

**to-ghx** uses temporary disk space for the restored JSON and a staged
paged GHX file. It passes the exact original note tokens to the standard
indexed writer. It compares the independently decoded count and record
digest before publication. Use the full desktop reader for this output.
Game constraints such as supported events, lanes and chronological order
still apply. No conversion substitutes a playable GHX for a GHCM file or
changes the original chart.

## What is stored

* The header contains `GHCM`, version byte 1, flags (bit 0 for chords and
  bit 1 for mixing), the occurrence count, decoded record bytes including
  framing, and tokenized metadata length. Integers use canonical unsigned
  base-128 encoding. Counts are limited to 64 bits and extents to 128 bits.
* One arithmetic stream starts with the existing GHXS key tokens for
  the normalized section skeleton. It then encodes all note fields in
  order. The model never resets at section, group or former block boundaries.
* Rows carry a section delta, one lane tag and the exact clock and suffix.
  Chords share the section, clock and 8-bit lane set across **adjacent**
  compatible notes. Each occurrence still has a separate rank tag, including
  duplicate lanes. The last tag ends the group. No mask bit emits a note.
  Unused bits, out-of-range ranks and missing end tags are errors. An upper
  bound of 256 buffered notes or 1 MiB of token data limits lookahead.
* Integer and short fixed-point times use a decimal scale and signed
  prediction residual. The predictor never generates a timestamp without
  a stored residual. A zero sustain, positive integer sustain or exact
  suffix is distinguished by the tag. Other supported spellings, including
  exponent notation, whitespace and higher lanes, use one literal token.
  Metadata is preserved semantically. Each UTF-8 note array is preserved
  byte for byte. Section order and note order are never sorted.
* The range coder uses a 32-bit interval and 16-bit probabilities. An
  online single-layer logistic mixer combines field history, recent bytes
  and, for tags, the current mask and lanes 1, 4, 8, 16 and 32 occurrences
  back. Counters occupy two fixed 256 KiB tables. The integer log-odds
  approximation, sigmoid and training step are defined in
  [continuous_mixer_research.py](../continuous_mixer_research.py).
  This is a small context-mixing experiment, distinct from PAQ and CMIX.
* A single final SHA-256 binds each little-endian 32-bit section and
  token length followed by the raw token, then the normalized metadata
  and the exact bytes from the header through the final range state.
  No block checksums, page directories, temporal indexes, count-as-N
  opcodes, note RLE or procedural pattern commands are present.

The tool applies the repository's individual-note and event checks.
It cannot establish how the original music or notes were authored.
The defaults are 10 million notes and 1 GiB of decoded record bytes.
Adjust `--max-notes` and `--max-bytes` for trusted larger inputs.
`GHX_MAX_MANIFEST_BYTES` controls the metadata budget. The section
skeleton remains resident. Each raw note has the existing 1 MiB limit.
The 64-bit count field alone does not demonstrate exabyte-scale operation.

## Measured sizes

Complete files, in bytes. The Python GHX `absolute` baseline uses 8 MiB
blocks, a compressed manifest, no temporal index and no identical-block
reuse. The comparison measures whole formats, including their different
framing and metadata. The last column selects the smaller mixed file per
chart. Every candidate was decoded and checked against the source.

| Input | Notes | GHX absolute | Rows order 0 | Chords order 0 | Rows mix | Chords mix | Auto mix |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 14 built-in difficulties | 5,018 | 16,026 | 46,773 | 46,131 | 12,024 | 11,887 | 11,781 |
| Fixed quads | 2,048 | 266 | 1,411 | 646 | 96 | 94 | 94 |
| Mixed chords and duplicate lanes | 2,048 | 1,049 | 1,937 | 1,472 | 892 | 1,078 | 892 |
| Irregular times and sustains | 2,048 | 4,022 | 3,988 | 4,026 | 3,969 | 4,009 | 3,969 |

The built-in inputs are the Psych exports of Demise, God's Hand,
Principality and Vigil in the 2.8.0 (GHX) engine. The default experiment
saved 26.49% against this GHX baseline. The existing GHXS v10 transport
used 8,231 bytes on the same inputs and remains smaller. All 14 experimental
archives were converted back to paged GHX and admitted by the native player.

The last three inputs are synthetic tests. Fixed quads use lanes
3, 0, 2, 1 and zero sustains at 125 ms intervals. Mixed chords draw
four lanes from 0 through 7 with Python Random seed 67, set the third
lane equal to the second every third chord, and alternate 25 and 0 ms
sustains. Irregular notes use independent 32 ms windows with random
jitter, lanes and sustains. In the mixed case the chord transform cut
stored timestamps from 2,048 to 512 but increased the mixed file size.

A separate continuity test encoded a 9,844,519-byte synthetic JSON
source with 680,000 individual notes and 170,000 regular timestamps.
The 14,604,440 decoded record bytes matched the independent ordered
digest. Its extremely regular pattern is unsuitable for extrapolating
storage needs. There is no distribution-independent size estimate for a
specific number of notes.
