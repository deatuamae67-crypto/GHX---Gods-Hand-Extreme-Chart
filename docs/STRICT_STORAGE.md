# Verified storage and ordinal access for individual notes

This is an experimental encoder and transport for the [explicit ordinal profile](EXPLICIT_ORDINAL.md). GHXO v6 still uses a GHX revision 4 compact prefix, an embedded GHO3 index and the 24-byte GHXO trailer. GHE4, GHE5 and GHE6 retain their existing formats. Run the research scripts from the checkout with Python 3.10+ and the libraries used by the explicit profile. The installed `ghx-tool` version remains unchanged.

For a record-list review, follow the [v1.0 data checks](WR_LIST.md). They add source verification and separate the technical report from the submission and staff decision.

The [native C++ v10 reader](NATIVE_STRICT_ENVELOPE.md) restores every record, reports the ordered digest and can write a bounded, ordinary GHX gameplay cache. Use the Python tools for the GHXO archive and independent source comparison.

## Desktop transport

Use `python strict_storage_research.py build song.json song.ghxs --engine-v10`
for a GHXS file that the full desktop reader in 2.8.0 (GHX) can decode.
This profile compares v10 projections with literal dictionary and ID
columns. It always tries independent frames. On a multi-block input it also
tries a second compression layer within the existing inner frame budget.
Paired columns compete with and without compact properties. For frames
up to 128 KiB the encoder also tests extra LZMA2 position and literal
settings within the same 64 KiB dictionary. This costs additional encoding
time and requires no new reader. The outer candidates are Zstandard,
DEFLATE and LZMA2. Earlier GHXS
versions and optional Brotli compression are excluded. The profile keeps
the smallest complete candidate tested, restores it, and checks its
source records before publishing a JSON import. The report's
`saved_vs_first_v10_trial` measures bytes saved against the first v10
trial. No older transport is measured by this profile.

Use a fresh destination. The switches `--max-notes`, `--expected-sha256`,
`--align-rows` and `--wr-list` remain available. This is a separate
profile from `--maximum` and `--fast`, both of which may choose older
transports. Source and gameplay limits still apply. The desktop tool
`ghx-paged-play song.ghxs --stream-events --event-digest` checks the
actual chart against the engine's lane, timing and note-type rules.
Keep the original Psych JSON for independent verification.

## From a chart to a verified archive

Use fresh output names on a filesystem that supports hard links. The build command accepts Psych JSON or an untrained GHX with base
revision 1 through 4. For charts saved by the game, use
`python strict_storage_research.py build song.ghx song.ghxs --engine-v10`.
The builder independently validates the original archive, then copies each
decoded note token in section order without a JSON export or intermediate
paged copy. The ordered source record digest must still match. If requesting
a record-list review of a GHX input, also supply the original JSON with
`--source-chart`.

```sh
python -m pip install -r requirements-codecs.txt
python strict_storage_research.py build song.json song.ghxs \
    --align-rows 65536 --packing columns-literal --maximum
python audit_explicit_ordinal.py song.ghxs --source-chart song.json --source-note-bytes
python strict_storage_research.py unpack song.ghxs restored.ghxo
```

Direct JSON import validates each note and preserves all UTF-8 bytes from the opening to the closing bracket of its array, including whitespace, escapes and decimal spellings. The builder streams the original arrays into a private GHXO v6 candidate, tracking the first-use dictionary and a separate positive-width ID for each position. It avoids an intermediate paged GHX. The report shows `direct_json` and `intermediate_bytes` for this path. When importing a paged GHX the builder validates the source with the independent decoder, disables decoded-block reuse, and checks each block and the ordered record digest again while constructing GHXO. A separate sequential ID walker checks the final result against every source note, section number and the parsed chart metadata before publication. Use `--source-note-bytes` for direct strict imports and for the fork's native JSON importer. The ordinary Python `ghx_paged.py pack` path uses canonical JSON for notes. Omit that switch for archives made from those canonical records.

For a readable inspection copy, add `--export-json inspect.json` to an audit. The [inspection procedure](WR_LIST.md#inspect-a-custom-file-without-the-game) describes byte limits and the independent reparse. A verification failure leaves the destination uninstalled.

Syntax validation for arrays of up to 128 bytes uses a local set of at most 4,096 exact values. A full set is cleared before inserting a new value. The independent bit walker caches short immutable dictionary values per block. Both paths still read every ID and check its order, section and digest contribution. Equal arrays occupy distinct slots. No cached value substitutes for a missing ID.

The audit reads GHXO directly or opens a `.ghxs` or `.ghxo.zst` transport in a private temporary directory. To replace a verified GHXO v3, v4 or v5 index while preserving every note frame, use `python upgrade_compact_ordinal.py older.ghxo new.ghxo`. Migration only publishes a smaller complete file.

The default admission limit is 10 million notes. Pass a suitable `--max-notes` to **each** command for larger charts. `build --expected-sha256 HEX` also checks a trusted ordered-record digest before publication. Compute it from the original records by hashing the concatenation of `uint32_le(section) || uint32_le(len(note)) || note` in input order. The note is the exact JSON byte string. Metadata is checked separately. Comparing the audit to an independent chart or digest establishes provenance beyond self-consistency.

`build` accepts explicit layout settings. `--align-rows N` merges verified source blocks and anchors cuts at multiples of N, up to 1,048,576. The 7 MiB raw target and 4,096-key bound can split a window earlier. Additional splits retain the next global anchor. With alignment disabled, the encoder respects source cuts and uses a 4 MiB target. The following packing choices all emit legal GHE6 frames.

| Packing | Dictionary before transport | ID pages before transport |
| --- | --- | --- |
| `standard` | Best ordinary representation | Compressed if smaller |
| `front` | Literal prefix transform if smaller | Compressed if smaller |
| `literal` | Best ordinary representation | Literal |
| `front-literal` | Literal prefix transform if smaller | Literal |
| `columns` | Literal keys | Compressed if smaller |
| `columns-literal` | Literal keys | Literal |

The columns choices also try GHXS v3. `--compact` includes v4 and v5. Use `--single-hash` with `build` or `optimize` to try the same projections with a 38-byte v6 header. `--decimal-columns` adds v7. Older readers require earlier versions. `build --format zstd` preserves the whole intermediate GHXO archive.

### Choosing an encoder search

* `--fast` compares a level 1–3 v1 baseline with a reduced set of v10 trials on one layout. It tries unranked paired decimal keys with compact properties, adding the two-layer predictor from eight blocks. If no layered trial fits, it can try one layer. Above 8,192 stored bytes it also tries ranking and above 128 KiB it tries ranked integer columns. This finite search trades some compression for lower latency.
* `--maximum` includes earlier trials and refines the best v6 or v7 projection with v8 and the v10 envelope. When v7 wins the first comparison, it also compares v9 and, for changed paired bytes, v10 with and without compact properties. For automatically selected layouts it can try additional block sizes. It also covers the fast candidates for that layout, including the low-level prefix and the paired refinement when the preliminary winner used integer columns. The search measures complete stored files and preserves earlier formats on ties.
* Both searches default to `columns-literal` on build. Neither changes the verification policy. The report lists completed trials, counts interrupted Zstandard frames in `stopped_trials`, duplicate inner frames in `repeated_inner_frames` and shared projections in `reused_projections`. The current winner bounds irreversible output bytes including headers. Exceeding that bound eliminates a candidate without estimating its uncompressed remainder.

For input prefixes up to 64 MiB the maximum search can reuse the same filtered bytes across projections with different checksum and first-integer encodings. Scratch files are private. It regenerates and checks the winning archive, compares the complete physical note prefix with the verified input and checks the trusted record digest if provided.

## Choosing the layout

The joint search evaluates bounded intervals and page sizes together. `choose_many` in `joint_boundary_page_research.py` shares work between multiple page budgets. For each interval it evaluates the union of admissible strides once. It retains scalar costs and tie breakers, solves a separate shortest path for each budget, and re-encodes each winning interval and stride once. Reused calculations still produce separate physical occurrences. The cap applies to expanded packed IDs per page, from 384 to 98,304 bytes. The graph retains the baseline edges and has at most 128 edges per input block. The [joint policy](JOINT_BOUNDARY_PAGE.md) describes the admissible strides.

```sh
python joint_boundary_page_benchmark.py --compare-caps
python select_explicit_partition.py song.ghx selected.ghxo --compare-joint
python strict_storage_research.py optimize selected.ghxo optimized.ghxs --compact
```

`--compare-joint` compares the same two policies with and without joint optimization. Add `--search-grid` to compare eight of each. The selector checks the complete GHXO byte count, metadata, record digest, count and ID accounting. Earlier candidates win ties. Optimality is limited to the evaluated choices. Optimizing GHXO size and optimizing transport size are separate objectives.

## One occurrence per ID

Every original record has a physical ordinal and a slot in a packed page. For K distinct section and JSON keys in a block, each slot occupies `max(1, ceil(log2 K))` bits, between one and twelve. A singleton dictionary still requires a positive-width slot for **every** occurrence. Keys use first-use order. A symbol resolves one record. Counts describe stream extents. The reader traverses each ID, checks first use, range, padding, size and digest, and compares actual coverage against the declared count. There are no chart-level repeat instructions, multipliers, generated sequences or alias pages. Standard byte compression can reduce physical storage below one bit per note on highly regular data. Eligibility is a decision for a list administrator.

## Transport formats

`pack --format zstd` stores an entire strict GHXO v3–v6 file as one checksummed, known-size Zstandard frame. `unpack --format zstd` returns the exact original bytes. Use the `.ghxo.zst` extension in the fork.

For GHXS, use a strict GHXO v6 source. `pack` writes v1. `optimize` compares v1 and v2, `optimize --columns` also compares v3 and `optimize --compact` also compares v4 and, starting at eight blocks, v5. Measurements include the external header and compressed bytes. A winner is restored and audited before it is linked into place. Ties favor the older transport, first-use order and earlier levels. The fork can terminate a trial once emitted bytes already preclude a win. Compression libraries and versions can make different valid choices.

GHXS versions 1 to 5 use the following 70-byte header. Offsets are zero based.

| Offset | Bytes | Contents |
| --- | ---: | --- |
| 0 | 4 | ASCII `GHXS` |
| 4 | 1 | Version 1 through 5 |
| 5 | 1 | Bits 0–1 hold stride code 0, 1 or 2 for 256, 1,024 or 4,096 notes. Bit 2 enables ranked dictionaries in v3–v5. All other bits are zero |
| 6 | 32 | Raw SHA-256 of the ordered records |
| 38 | 32 | `SHA256(header[0:38] || SHA256(uncompressed_body))` |
| 70 | remaining | One dictionary-free, checksummed Zstandard frame with content size and at most a 128 MiB window. In v5 this wraps exactly one other frame |

GHXS v6 uses a 38-byte header with the same magic. It retains a binding over the controls and the complete uncompressed projection.

| Offset | Bytes | Contents |
| --- | ---: | --- |
| 0 | 5 | ASCII `GHXS` and byte 6 |
| 5 | 1 | Same stride and rank bits as v4. Bit 3 selects the v5 projection and the second compression layer. Bits 4–7 are zero |
| 6 | 32 | `SHA256(header[0:6] || SHA256(uncompressed_body))` |
| 38 | remaining | The same checksummed Zstandard bytes as v4 or v5 |

Checksums bind the contents and detect corruption. Authentication of an outside source requires a trusted digest. Trailing data, concatenated frames, malformed extents and failed inverses are rejected.

1. **v1** stores the complete byte-exact GHX4 prefix. GHO3 is rebuilt from the physical frames. A tuned original index can have a different size.
2. **v2** stores `uvar(chart_bytes) || chart_json || uvar(total) || uvar(blocks)` followed by `uvar(frame_bytes) || compact_frame` for each physical block. Unsigned integers use minimal little-endian base-128 encoding. Every frame includes its original block digest. Restoration builds an unindexed GHX4 directory with 256 rows per directory page, then GHO3 and the trailer. The chart and exact note frames survive. Directory layout, manifest serialization and locator metadata can differ.
3. **v3** uses the v2 projection with the filter below. The outer frame length counts the filtered frame. GHE4 and GHE5 pass through. The filter reverses to the original GHE6 bytes.
4. **v4** applies the v3 filter, then omits only the 32-byte block digest immediately following each compact tag, row count and raw length. The outer frame length excludes these bytes. Reconstruction visits all positive-width IDs and hashes the actual records to regenerate each digest. The ordered digest must match the one in the header before index publication. The resulting archive goes through normal full verification again. This additional pass increases opening time.
5. **v5** uses the v4 projection with the first-integer predictor below. It applies ordinary Zstandard twice. The outer frame decodes to exactly one inner Zstandard frame of at most 1 MiB. The same content size, checksum, dictionary, window and trailing-data checks apply to both layers. The header binding hashes the fully decompressed projection. Decoding stops after two layers. The encoder tries inner and outer levels 3, 14, 19 and 22, and discards a trial as soon as its inner frame exceeds the budget. The second layer can reduce the overhead of many small compressed blocks on regular input.
6. **v6** strips the second copy of the ordered-record digest. Bit 3 clear selects the v4 body. Bit 3 set selects the v5 body. This always saves 32 bytes for the same body, so single-hash search can skip the corresponding long header. The reader checks the projection binding first. It computes the ordered digest while rebuilding the block digests from all IDs, writes the result in GHO3, then verifies the reconstructed archive again. V6 has no independently supplied record digest in its transport header. Check a trusted original digest or use `--source-chart` to establish source identity, including when a different valid chart has its own correct binding.

7. **v7** retains the 38-byte header with version byte 7. Bit 3 clear uses independent decimal dictionaries and one compression layer. Bit 3 set carries the first grid position to the next dictionary and uses two layers, with the same limits as v5. The decimal transform below replaces the integer-prefix transform. ID storage is unchanged.
8. **v8** retains the 38-byte header and the v6 binding over the first six bytes and the uncompressed projection digest. Bits 0–1 select stride, bit 2 selects rank, bit 3 selects carry with two layers, and bit 4 selects decimal instead of integer dictionaries. The upper three bits select the outer codec. This version also encodes common JSON keys in the chart metadata.

9. **v9** uses the v8 controls, metadata tokens, integrity binding and outer codecs. Version byte 9 requires the decimal flag (bit 4). The paired filter changes only the literal dictionary. ID extents, order, width, directory and per-page filters are unchanged.

10. **v10** uses the v6 binding, the syntax code and shorter frame headers described below. Bits 0–4 retain the v8 meanings. Bit 5 selects paired fields and requires bit 4. The outer mode is `(control >> 5) & 6`. Version 8 and 9 still require bit 5 to be zero.

The GHXS version refers only to the transport. Every GHXS version restores a GHXO **v6** with an embedded GHO3 index. The reconstructed transport directory and offsets need no external sidecar.

### Column and bit-plane filter

The compact frame tag, row and byte counts, GHE6 header, ID-page directory and compressed components remain intact. Within GHE6 the original dictionary length still describes the inverse. The filtered dictionary ends where the known directory size and page-data length begin.

For a mode-zero dictionary, write the K unsigned section integers, then K integer-prefix codes. A JSON note starting with `[` followed immediately by a canonical unsigned decimal integer from 0 to 2,147,483,647 can lift that exact prefix into the code. Code zero preserves the entire note and resets the previous integer to zero. A lifted prefix uses `1 + zigzag(current - previous)` with the predictor initially zero in the v3 and v4 projections. All residual bytes retain their spelling, including decimal and exponent suffixes. The filter performs no floating-point conversion.

For the v5 projection the first literal dictionary starts with predictor zero. Later literal dictionaries start with the integer lifted from the **first** key of the preceding literal dictionary, or zero if it had no liftable prefix. Other dictionary modes and older compact tags leave the state unchanged. Inside a dictionary, use the preceding key as usual. The state contains one integer, local to this projection. No note or ID is inferred from this value.

Split the remainder after its first two comma bytes, including each comma in the preceding field. Missing fields are empty. This is a byte split, so escaped strings and extra commas are reversible. For each of three columns write K unsigned byte lengths followed by each field's bytes. Subtract the corresponding byte of the previous field modulo 256 wherever both exist. The predictor starts empty for each column. The inverse rejects alternative encodings by comparing the canonical forward transform. Sections, codes and lengths use canonical unsigned base-128 integers.

When bit 2 is set, apply a stable numerical sort before encoding the dictionary columns, only on frames with both a literal dictionary and all literal ID pages. Sort by lifted integer, using zero for unliftable keys. Ties keep the original first-use order. Write every original ID as its new rank using exactly the same width, including tail groups. During the inverse, recover the original key indices from first encounters of ranks across the entire frame. Reject IDs outside the dictionary, unused ranks, nonzero padding and an ordering inconsistent with the stable sort. This bijection preserves the exact GHE6 dictionary, every ID slot and all original bytes after inversion. The encoder also measures the original ordering.

If all ID pages are literal, transpose complete groups of eight IDs **within each page**. For G full groups, bit j of record `8g+i` becomes bit i of byte `jG+g`. Groups never cross pages. The mode byte, up to seven residual IDs and padding remain untouched. Every bit is stored, including the bits of equal IDs. A stream containing compressed pages bypasses this permutation.

### Exact decimal dictionaries in v7 through v10

The transform acts only on a literal GHE6 key dictionary. It cannot create notes or change the number of packed IDs. Write a grid rate as a minimal unsigned varint and six columns of K varints each. Column order is section, position code, precision flags, signed error as zigzag, lane and suffix symbol. Append first-use suffixes as length-prefixed byte strings. The decoder accepts rates from 1 to 15,000. The encoder examines at most 64 fractions, tries rates from 1 to 1,024 and uses 15,000 as fallback. The original BPM and all times remain unchanged.

For an unsigned timestamp with integer part `ip` below 2³¹, fraction `f` with `p` decimal digits (0–14) and a lane of at most nine digits, use integer arithmetic throughout.

```text
scale = 10 ** p
q = (ip * rate + 7500) // 15000
a, b = divmod(q * 15000, rate)
predicted_fraction = (b * scale + rate // 2) // rate
residual = (ip - a) * scale + f - predicted_fraction
```

If `abs(residual) < 2**30`, store `1 + zigzag(q - previous)`, the precision, the exact residual, the original lane and the suffix after the second comma. Bit 4 of the precision field marks four original whitespace gaps, joined by commas and followed by a comma at the start of the suffix. Reinserting digits with exactly `p` places recovers trailing zeros too. The previous position starts at zero or the **first** position of the preceding literal dictionary when carry is enabled.

A zero position code resets the predictor to zero and stores the whole note as a separate literal. This covers signed times, exponents, unrecognized spellings and large errors. Only lifted suffixes can share a symbol. Re-encoding the inverse must yield the original bytes with the same rate. See [the reference transform](../strict_decimal_research.py).

### Paired decimal fields in v9 and v10

Use the same predictor and fallback as v7. For K literal keys, write the rate and the following four columns. Integers are canonical unsigned base-128 values of at most 32 bits.

1. K section numbers.
2. K position codes.
3. K lane and suffix entries. For lanes 0–7 write `8 * suffix_index + lane`. For a larger lane write `32768 + suffix_index`, then the lane in the range 8–999,999,999. A suffix index must be smaller than K, which is at most 4,096. The two forms are disjoint.
4. K indices into a local table of pairs of precision flags and zigzag errors. The next new pair receives the next index starting at zero. Each index can refer to an existing pair or introduce exactly one new pair.

Let P be the number of pairs encountered. Append P pairs as alternating precision and error integers in first-use order, then the ordinary v7 length-prefixed suffix table. A literal fallback retains its entire note, with zero precision, error and lane. Re-encoding must produce the exact input. The inverse rejects skipped indices, duplicate pairs, invalid escapes, incorrect sizes and out-of-range values. These tables describe individual dictionary properties. A note occurrence still requires a separate ID in the page stream.

For example, the consecutive keys `[0,0,0]`, `[0,7,0]` and `[1,8,2]` in one section use lane entries `0`, `7` and `32769, 8`. Their three precision/error indices are `0, 0, 0` with the single pair `(0,0)`. The note count is verified by walking the ID pages independently of this table.

### Metadata and outer codecs in v8 through v10

The chart byte length counts the tokenized chart. Each unescaped exact key token includes the quotes and the following colon. Control bytes 1 through 31, skipping 9, 10 and 13, map in order to the following names.

```text
song notes sectionNotes mustHitSection bpm keyCount lengthInSteps
sectionBeats typeOfSection changeBPM altAnim gfSection player1 player2
gfVersion speed stage validScore needsVoices events arrowSkin splashSkin
offset mania length artist difficulty format
```

Both stored and expanded metadata obey the manifest budget. The inverse rejects zero bytes and noncanonical spellings. Neither arbitrary values nor note IDs are tokenized.

| Outer code | Payload |
| --- | --- |
| 0 | A checksummed Zstandard frame, as in v6 |
| 2 | Raw DEFLATE |
| 4 | Raw LZMA2 with a 65,536-byte dictionary |
| 6 | Brotli when compiled or installed |

Nonzero codes carry a minimal unsigned length of the decoded outer bytes. This length is at most 1 MiB and the compressed stream must fit within it. The decoder requires exact termination with no unused input. For two layers, the outer result is exactly one checksummed Zstandard frame. The final SHA-256 covers the fully decoded projection. The optimizer measures whole files, including all controls and lengths. It retains the earlier result on ties. The search makes no guarantee about unevaluated configurations.

### Compact envelope in v10

The projected body is `uvar(chart_bytes) || chart || uvar(total) || uvar(blocks)`, then the physical frames in order. Each frame has a minimal unsigned length except the last, whose extent is the remaining bound body. An empty chart has zero frames and no trailing data. A WR chart must contain at least one note.

Apply the v8 metadata tokens first. In the tokenized chart use the first matching syntax string, scanning from left to right. Byte codes 128–144 denote the following byte literals in order. The hex escapes below each specify one byte.

```text
{\x01{    {\x04true    {\x04false    ,\x04true    ,\x04false
,\x03[]   {\x03[]      ,\x02[        {\x02[       ]}}
\x01"     ,\x17[]      ,\x17[        },           []    ":[    ":
```

Append codes 145–200 by iterating the 28 v8 key codes in order, first with a comma prefix and then with a left brace prefix for each. A literal byte from 128 to 255 uses `00` and that byte. Literal NUL, unused syntax codes, oversized expansion and noncanonical encodings fail. These substitutions apply only to chart metadata with empty note arrays. The [syntax table](../strict_envelope_research.py) is normative.

Hash-free GHE4/5 frames keep tags 54 and 55. For GHE6 write a control byte, the row count and raw record extent, then the optional fields below. All numbers except the control and dictionary mode are minimal unsigned base-128 values. The control bits have the following meanings.

| Bits | Meaning |
| --- | --- |
| 0–2 | Stride code 0–4 for 256, 1,024, 4,096, 16,384 or 65,536. Codes 6 and 7 cannot collide with the legacy tags. |
| 3 | Set exactly when K equals rows and the raw dictionary length equals the raw record extent. Otherwise write K and the raw dictionary length. |
| 4 | Set exactly when the page stream has `ceil(rows/stride) + ceil(rows*width/8)` bytes. Otherwise write the page stream length after the dictionary fields. |
| 5 | A nonzero dictionary mode. If set write the mode byte and the stored dictionary length. Otherwise the mode is zero and the stored length equals the raw length. |
| 6 | Compact properties and the Gray filter. Requires paired fields and mode zero. |
| 7 | Reserved and required to be zero. |

The frame then carries the filtered dictionary, original directory and page stream. The reader restores tag 56, the GHE6 magic, row count and other derived fields. It validates all components and the full first-use dictionary order, checks each ID and regenerates the record hashes. There is no implicit occurrence when K equals rows.

With bit 6 set, make the following changes to the paired filter.

* A common section smaller than `0xffffffff` uses its value plus one. Otherwise write zero followed by K explicit section numbers.
* A precision value below 15 and error code below 16 use one byte `precision | (error << 4)`. For every other pair write byte 15 followed by the two original varints. Other values with low nibble 15 are reserved.
* For an N-byte suffix ending in `]` whose preceding characters all belong to `0123456789.-+eE`, write `2*N-1` then the character indices in four bits each, low nibble first. Restore the terminal bracket. The last unused high nibble must be zero. All other suffixes use `2*N` and N unchanged bytes. Re-encoding must match the input exactly, including spacing and exponent spelling.
* On literal ID pages with width greater than one, treat each complete bit plane as a little-endian bit string `x` of G bytes. Store `x XOR (x >> 1)` in exactly G bytes. Invert with successive XOR shifts of 1, 2, 4, … while the shift is below `8*G`. Keep the page marker, any final group of fewer than eight slots, padding and compressed pages unchanged. Every position still contributes its original number of bits.

The writer can flush ordinary Zstandard blocks near physical frame boundaries in a layered trial. It compares 64 and 128 KiB alignment targets and records the winning target in `inner_alignment` when used. This requires no new decoding operation. The one-frame, checksum, expansion and 1 MiB inner limits remain in force.

### Limits and access cost

The Python reader and the fork normally cap a materialized transport at 8 GiB. The standalone audit CLI (including `ghx-audit.pyz audit`) accepts `--max-archive-bytes N` for an explicitly budgeted `.ghxs` or `.ghxo.zst` transport; the default is unchanged. This is separate from `--max-notes` and `--max-export-bytes`, and does not guarantee that the host has sufficient disk or memory. The projected stream and reconstructed file each have limits. Scratch space also includes temporary directories, index spools and, during encoding, trials. Keep the local input immutable. `open_view` owns its temporary archive until the context exits.

```python
from strict_storage_research import open_view

with open_view("song.ghxs", max_notes=10_000_000) as chart:
    print(chart.audit()["explicit_ids"])
    if chart.total:
        section, note = chart.record_at(0)
```

In Python, `chart.snapshot(max_bytes)` creates an optional independent lookup. The budget counts retained binary tables, including frames, offsets, keys, packed slots and anchors. It excludes Python object overhead, the original reader and construction scratch space. Insufficient budget raises `ValueError` and leaves the disk reader usable. The snapshot owns its immutable buffers after the reader closes.

```python
with open_view("song.ghxs", max_notes=100_000_001) as chart:
    lookup = chart.snapshot(256 << 20)
if lookup.total:
    section, note = lookup.at(lookup.total - 1)  # read-only memoryview
```

The Python snapshot uses fixed-stride keys when all lengths agree, otherwise two-byte or four-byte offsets with a final extent. A dictionary sharing one section stores that section only once. The compact layout is in memory only; every packed ID slot and exact JSON note remains unchanged. The retained-byte budget is checked against the actual layout, not the physical dictionary size in the archive. Both native and Python snapshots use direct division on uniform layouts and an anchor every 4,096 positions on irregular ones. The fixed lookup bound applies to the zero-copy ordinal query after admission. Building, hashing, saving, validating and traversing N occurrences all require at least N individual visits. To measure each phase and compare every result to an independent bit reader, run the following command.

```sh
python tools/benchmark_strict_access.py song.ghxs --check-all --queries 1000000 \
    --max-notes 100000001 --max-bytes 268435456
```

The standalone C++ `OrdinalReader` accepts a reconstructed GHXO. Its fourth constructor argument sets an optional snapshot byte budget, zero by default. After full admission, `lookup()` returns a pointer when the complete table fits. `lookup()->at(i)` borrows an immutable note view. Keep the reader alive. On insufficient budget, use `visit(i, callback)`. A separate bounded authentication table avoids replaying already verified unchanged blocks on cold reads.

The C++ snapshot stores exact packed IDs, dictionary bytes, offsets and frame descriptors. A uniform layout with an optional short tail uses integer division and needs no anchor table. For irregular layouts it stores an anchor every 4,096 ordinals. Direct ordinal lookup has a fixed bound in chart length, with at most 12 frame comparisons after an anchor and a three-byte ID window. Equal-length dictionary keys use a fixed stride. Variable-length keys use two-byte offsets when the indexed dictionary fits in 65,535 bytes and four-byte offsets otherwise. Memory grows with the input. Import, verification and a full traversal must each inspect every occurrence. Copying a returned note costs its byte length. Timing searches, gameplay and compression trials have their own costs.

### Read a transport directly from a ZIP member

Choose one exact member name; no member is extracted to a directory. Only
unencrypted stored and DEFLATE-compressed ZIP entries are accepted. Duplicate
names, missing entries, malformed archives, incorrect CRCs and budget
violations are rejected. The complete transport is still admitted through
the ordinary verified reader, including its private temporary GHXO restoration.
This does not make compressed transport admission constant time or remove
the need for scratch disk. ZIP directory parsing uses the Python standard
library; the member budget does not measure total directory memory.

```sh
python audit_explicit_ordinal.py bundle.zip --zip-member charts/song.ghxs \
    --source-chart song.json --source-note-bytes
```

`--max-member-bytes` limits the uncompressed ZIP member (the GHXS/GHXO.ZST
transport), independently of `--max-archive-bytes` and `--max-notes`.
Both byte budgets default to 8 GiB. This mode checks occurrences and permits
an inspection JSON export, but does not perform WR submission identity checks;
use the actual transport file for those checks. The report names the ZIP
member and reports restored archive accounting, not the size of the ZIP
container. Python callers can use `strict_storage_research.open_zip_view`.

## Exact frame search on build

When both the alignment and packing are left automatic, `build --maximum` first measures the usual literal-column layout. For an average of at most two logical bits per ID it also compares up to six exact divisors of the note count using front-coded keys. The candidates are the largest three eligible sizes in each of 8,192–16,384 and 16,385–65,535 rows. The estimated raw frame must fit in 7 MiB and there must be at least eight frames. Byte and dictionary limits can impose earlier cuts. Only an actual reduction of the complete file wins. The report includes `layout_trials` and `saved_vs_first_layout` for this search. Each trial visits all records. Use explicit `--align-rows` and `--packing` to repeat one choice directly. The search does not establish a global optimum.

For v8 through v10, alternative byte codecs are only tried on outer inputs up to 1 MiB. The writer also compares LZMA2 literal-context settings and Brotli windows up to 128 KiB of input, with two more Brotli choices up to 8,192 bytes. Paired maximum trials also try LZMA2 preset 9 extreme with zero literal and position bits up to 128 KiB. These parameters are contained in the stream. The decoder requires no out-of-band hints.

## Checks

```sh
python -m unittest discover -s tests -p 'test_strict*.py' -v
python -m unittest discover -s tests -p 'test_joint_boundary*.py' -v
cmake -S native -B build/native -G Ninja -DCMAKE_BUILD_TYPE=Release \
    -DGHX_ORDINAL_RESEARCH=ON -DGHX_EXPLICIT_ID_RESEARCH=ON -DGHX_EXPLICIT_ORDINAL_RESEARCH=ON
cmake --build build/native --target ghx-ordinal-research-test
PYTHONPATH=. python tests/native_explicit_lookup.py build/native/ghx-ordinal-research-test
```
