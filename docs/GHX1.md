# GHX1 — draft binary specification (v0.8)

Status: experimental; format identifier GHX1, version 1. Not yet approved by any record list. All integers in the container are unsigned little-endian. Offsets refer to physical byte positions. No implicit note generators, note-count multipliers, nested archives, or cross-block aliases exist in this version.

## Logical chart

The initial interchange model is a Psych-style JSON object containing song.notes, an ordered array of section objects. Each existing sectionNotes array is represented by its original sequence of note arrays. Each record contributes exactly one note, including when two records are equal. Fields beyond the first three note fields are retained. The rest of the JSON document is retained in the manifest, with sectionNotes arrays replaced by empty arrays. An absent sectionNotes key remains absent. Duplicate JSON object keys and non-finite numbers are rejected. Numeric values are parsed as integers or exact decimals, not binary floats. Whitespace, numeric spelling, and original file bytes are not guaranteed to round-trip; JSON value and note sequence equivalence are the contract.

## Layout

- File header: ASCII GHX1, followed by u32 container revision (1 or 2; revision 2 adds an embedded temporal index, see below).
- Zero or more independently coded blocks, in original note order.
- Store the UTF-8 JSON manifest directly (GHXE), in an ordinary zlib envelope (GHXZ) or in the preset zlib envelope (GHXD).
- The fixed 52-byte footer contains the four-byte ASCII envelope tag, the u64 manifest offset, the u64 stored length and the 32-byte SHA-256 of the stored bytes. No bytes follow the footer.

Block header (52 bytes): ASCII BLK1, u8 codec, three zero reserved bytes, u32 record count, u32 uncompressed byte count, u32 stored byte count, 32-byte SHA-256 of the uncompressed block. The payload immediately follows.

Uncompressed block: concatenated records. Each record is u32 section index (zero-based), u32 JSON payload byte count, and exactly that many UTF-8 bytes encoding one JSON note array. No padding. Every declared record must be consumed and no unparsed bytes may remain. Section indices must be nondecreasing across blocks. A note must belong to a section with an explicit sectionNotes array in the manifest. The first three fields are numeric time, integer lane value, and numeric sustain length. Additional fields are preserved unchanged as JSON values.

Codec IDs: 0 stored; 1 zlib-wrapped DEFLATE; 2 bzip2 stream; 3 XZ (LZMA2). Exactly one stream per block; concatenated streams and trailing bytes are invalid. The compressor may pick any supported codec per block, always preserving the decoded bytes. Extended codec IDs 4, 5 and 6 encode the predictive column transform defined below with DEFLATE, bzip2 and XZ respectively. Older v0.1 readers reject these new IDs; v0.2 readers also support all v0.1 files. Reference profiles fast (original stored/DEFLATE), legacy-max (original 0–3), balanced (0–2 and 4–5), max (0–6), v02-absolute (0–6 with additional compressor settings), v03-absolute (v02-absolute plus IDs 7–10), v04-absolute (v03-absolute plus IDs 11–12), v11-absolute (v04-absolute plus IDs 13–15), v12-absolute (v11-absolute plus ID 16), v13-absolute (v12-absolute plus ID 17), v14-absolute (v13-absolute plus ID 18), absolute (v14-absolute plus ID 19). Codec settings are encoder policy, not format semantics.

Manifest object has keys chart (the JSON skeleton), blocks (array of physical block offsets), notes (integer total). Offsets must be contiguous and in ascending order, starting at 8 and ending at manifest offset after the final block. The header counts and manifest total are not proof of actual note count: validate decoded records and hashes. SHA-256 detects corruption, not authenticity.

## Resource policy and access

Reference implementation caps raw/stored blocks at 8 MiB each, individual note payloads at 1 MiB, metadata at a configurable byte budget (default 64 MiB since v0.17) and XZ decoder memory at 128 MiB. Default encoder block target is 1 MiB. Decoder must enforce limits before allocating or decoding. CLI validation/export uses an explicit maximum number of decoded notes (default 10 million). Output is streamed; no expanded temporary chart is required. Block offsets allow selective decoding but a timestamp index, C++ runtime, editor support, and arbitrary-precision on-disk indexing are future work. Physical offsets and per-block/section fields in v1 are deliberately finite.

## Validation

Full validation checks framing, manifest hash, every block hash, record count, section membership and ordering, and exact end-of-stream. For equivalence to a source, independently enumerate the source notes and compare the normalized JSON metadata and each ordered record. Identical notes are not coalesced. The reference verify command checks source equivalence. The separately implemented validate_ghx.py checks structure and independently enumerates every decoded record; it does not verify equivalence to a source file.


## Predictive columns (v0.2 codec IDs 4–6)

The payload is u32 transformed length followed by exactly one compressed stream (codec ID minus 3). The transformed length must be 24–8 MiB. The block hash and raw byte count still refer to the original unfiltered records, including record headers.

The uncompressed transformed stream begins with six u32 values: number of rows, and byte lengths of the five following streams, in order: section, timestamp, lane, sustain, extra fields. Every stream has exactly one token per row; the decoder must consume every stream completely and reconstruct exactly the declared raw byte count. There are no run-length instructions, repetitions, aliases or multiplicity fields in the column representation. Compression of these streams is generic and lossless.

Unsigned integers inside columns use canonical unsigned LEB128 (at most ten bytes, 64 bits, no redundant high zero groups). Signed values use ZigZag (nonnegative x maps to 2x; negative x maps to -2x-1). The section column contains one signed difference from the previous section (initially zero) per row; reconstructed sections must be u32.

For each of the three numeric columns, each token begins with one byte:
- 0–12: decimal scale s; followed by a ZigZag integer residual. The exact coefficient c (absolute value at most 10^18) is reconstructed from prediction + residual. Its spelling is its absolute decimal digits left-padded to at least s+1 digits, with a decimal point s digits from the end if s>0, and a minus sign if c<0. Leading zeros beyond this rule are not introduced. This preserves trailing decimal zeros.
- 13: literal numeric spelling, unsigned LEB128 byte length followed by that many bytes (max 1 MiB); predictor state unchanged.
- Other values: invalid.

Each numeric column maintains independent last coefficient and last gap for each scale, initially zero. Timestamp predictor: last + gap (second order). Lane predictor: last (first order). Sustain predictor: zero (direct). After a predicted token update gap = coefficient - last, then last = coefficient. Plain fixed-point decimal spellings that can be reconstructed exactly are eligible. Scientific notation, negative zero and large or high-precision numbers use the literal representation; there is no rounding or floating-point arithmetic in the transformation.

The extra-fields stream stores one unsigned LEB128 byte length and that many bytes per row (zero allowed). Nonempty tails start with a comma; the remaining bytes contain the exact JSON suffix after the first three fields, excluding the closing bracket. A raw note is reconstructed as ASCII '[' + timestamp + ',' + lane + ',' + sustain + tail + ']'. A u32 section and u32 byte length precede each reconstructed note. Both validators subsequently parse and validate the reconstructed note array.

Default 1 MiB raw block target is unchanged; the CLI permits choosing a target up to 8 MiB. The compressor retains the smallest complete payload among tested candidates; v0.2 max includes all v0.1 max candidates at identical block boundaries, while absolute includes max plus extra zlib strategies, bzip2 levels and XZ settings. This is a finite search, not an absolute information-theoretic optimum.


## Additional entropy codecs (v0.3)

Codec 7: one standard Zstandard frame without an external dictionary, with an explicit content size equal to the raw block size and window size at most 8 MiB. No skippable frames, concatenated frames or trailing bytes. Codec 8: u32 filtered length plus a codec-7 frame, followed by inversion of the v0.2 column transform. Codec 9: bytewise static order-0 rANS, defined below. Codec 10: u32 filtered length plus codec-9 stream, followed by column inversion. Filtered lengths obey the same limits as IDs 4–6. Hashes continue to cover the original unfiltered records.

### Static byte rANS

Payload: u16 alphabet size (1–256); that many sorted entries of u8 symbol and u16 positive frequency; u32 initial decoder state; remaining renormalization bytes. Frequencies sum to M=4096. Let C[s] be the sum of frequencies of smaller symbols. State lower bound L=2^23. The initial state lies in [L,256L). For each output byte, take r=x mod M; select the symbol s whose interval [C[s],C[s]+f[s]) contains r. Emit that byte, then set x=f[s]*floor(x/M)+r-C[s]. While x<L, consume the next byte b and set x=256x+b. Decode exactly the known raw or transformed byte length. Require final state L and no unconsumed bytes. Reject malformed tables, invalid states, truncation, or mismatched sizes. The frequency model contains byte frequencies, not note counts. Every byte of the input is encoded and decoded; no new chart-level operation is added.

The encoder uses normalized empirical byte frequencies and reverse traversal with byte renormalization. Normalization is encoder policy; readers accept any valid frequency table.

### Search policy

The v0.2 Absolute profile remains available as v02-absolute; v0.3 absolute adds rANS and, when the optional pinned Python Zstandard binding is installed, Zstandard levels 3, 9 and 19. The exact candidate set depends on installed codecs. Both conventional records and filtered columns are tested. Readers without Zstandard support can still decode other IDs, but must reject IDs 7–8 with a clear missing-dependency error.

The --optimize-blocks option tries complete archives at explicitly selected raw block targets. It compares total physical file sizes, verifies the winning file against the original and the independent validator, then publishes atomically. This uses temporary compressed files and repeated source scans; the source must remain unchanged during the search. It is not a mathematical optimum. Older readers cannot decode new IDs; the v0.3 reader retains support for older IDs.


## Independent column compression and contextual coding (v0.4)

Codec 11 independently compresses the five v0.2 predictive columns. The payload begins with u32 row count and five consecutive 13-byte entries: u8 flags, u32 original column length, u32 intermediate length, u32 stored length. Five stored payloads follow in column order. All lengths are positive, each original column length is at least the row count, each stored length is no greater than the intermediate length, and the sum of original column lengths plus 24 must be at most 8 MiB. No trailing bytes. The lower seven flag bits are the independent byte codec ID, restricted to 0,1,2,3,7,9,12. No nested column containers are allowed. The high bit denotes the suffix dictionary transform, permitted only on the fifth column. Without that flag original and intermediate lengths must agree. First decode each payload to its intermediate length, then invert the suffix dictionary when flagged. Rebuild the v0.2 column header with row count and original lengths and invert the v0.2 transform, verifying all tokens and the outer raw length/hash.

Suffix dictionary intermediate representation: canonical unsigned LEB128 entry count (1–256), then entries as LEB128 byte length and exact bytes. Entries must be unique, start with a comma, and have total content length at most 65536 bytes. Then exactly one LEB128 symbol per row: 1..entry count selects the corresponding field; 0 means a literal suffix (LEB128 length and bytes, possibly empty). No other symbols or trailing bytes. The decoder reconstructs the original fifth column as one length-prefixed suffix per row. A reference describes a field, never an entire note or a number of notes. The encoder selects repeated nonempty suffixes from the current block; dictionary use is optional and is selected only when the complete compressed column is smaller.

Codec 12: contextual byte coding. Each byte belongs to context 16 for the first byte, otherwise the high nibble (0–15) of the immediately previous decoded byte. Payload: 17 consecutive entries in context order 0..16, each u8 method (0 stored, 1 static byte rANS as defined above), u32 decoded length, u32 stored length. Payloads follow in order. Decoded lengths sum to the known byte length; context 16 contains exactly one decoded byte. Stored lengths may be zero for empty stored streams, must not exceed decoded lengths, and must equal decoded lengths for method 0. Method 1 is allowed only for a valid nonempty rANS stream. Consume the next byte from the current context, append it to the output, then choose its high nibble as the next context. Require every context to be consumed exactly and no trailing data. This is a finite static conditional model, not adaptive PAQ/CMIX or a full 256-context order-1 model.

The encoder retains all v0.3 candidates in the frozen v03-absolute profile. The v0.4 absolute additionally evaluates codec 12 on unfiltered data and codec 11 on predictive columns, testing supported subcodecs per column and a dictionary candidate on the suffix column. It retains the smallest complete payload, including all framing overhead. Existing files are unchanged; older decoders reject IDs 11–12. Optional Zstandard is required to decode a column that selects ID 7.


## Adaptive arithmetic coding and compact columns (v0.5)

Codec 13 is a binary range stream with a deterministic adaptive probability mixture. Codec 14 stores u32 filtered length followed by codec 13 of the v0.2 column representation; the inverse transformation restores the original records. Both sizes obey the existing 8 MiB limit. Codec 15 stores independent columns using a compact directory defined below. The outer raw length and SHA-256 are unchanged.

### Probability model

Each byte is coded MSB first. Maintain a 24-bit history h of the previous three decoded bytes (initially 0), and a prefix p initially 1 for each byte. After each bit b, p becomes 2p+b; after eight bits the byte is p-256, and h becomes ((h<<8)|byte) & 0xFFFFFF.

Four predictor tables have sizes 256, 65536, 65536, 65536. Each entry stores a probability q of bit zero on scale 4096, initially 2048, and a confidence count c initially 0. Keys for each bit are:

- k0 = p
- k1 = ((h & 255)<<8) | p
- k2 = (((h & 65535)*257) XOR (p*251)) & 65535
- k3 = (((h & 65535)*40503) XOR ((h>>16)*509) XOR (p*257)) & 65535

Predict P = clamp(floor(sum((1+c)*q)/sum(1+c)),1,4095). On actual bit b, target T=4095 for zero, 1 for one. Move each selected q toward T by ceil(abs(T-q)/32); increment c up to 15. The tables are independent even when numerical keys coincide. All operations are integer exact. This is a bounded confidence-weighted context mixture with hashed order-2 and order-3 predictors, not PAQ/CMIX.

### Binary range stream

Initialize unsigned 32-bit range R=0xffffffff, encoder low=0 (wider integer), cache=0 and pending=1. For each bit, B=(R>>12)*P. For zero R=B; for one low+=B and R-=B. While R<2^24, multiply R by 256 and perform ShiftLow. ShiftLow computes lo=low & 0xffffffff, carry=low>>32. If lo<0xff000000 or carry!=0, emit (cache+carry)&255 then pending-1 copies of (255+carry)&255; set cache=lo>>24 and pending=0. Increment pending and set low=(lo<<8)&0xffffffff. After the last bit perform ShiftLow five times.

Decoder requires at least five bytes and first byte zero. Initialize code from bytes 1..4 in big-endian order, require code<R. For each bit calculate B as above. If code<B decode zero and R=B; else decode one, code-=B, R-=B. While R<2^24 multiply R and code by 256, adding the next encoded byte to code. Reject missing bytes or code>=R. Update model after each bit. Decode exactly the known byte length; require all encoded bytes consumed and code=0. The independent validator repeats the state machine separately.

### Compact mixed-column directory (codec 15)

Canonical unsigned LEB128 row count, then five entries in column order. Each entry consists of u8 flags, LEB128 original length, LEB128 intermediate length only when flags bit 7 is set, and LEB128 stored length. Without bit 7 the intermediate length equals original length. Stored column payloads follow in order. All existing codec 11 size/dictionary rules apply. Byte subcodec 13 (arithmetic) is additionally permitted by v0.5 readers in mixed columns. No recursively nested mixed payloads. Encoder emits subcodec 13 only inside codec 15. The fixed codec 11 directory remains supported and the v04-absolute profile generates only IDs 0–12.

The new absolute profile retains all v04-absolute candidates and compares compact directories, independently chosen arithmetic column candidates, raw and filtered arithmetic. The pure-Python encoder currently only tries arithmetic for candidate streams at most 65536 bytes, to bound search cost; decoder supports the normal block limit. This threshold is encoder policy, not wire format. Selection compares full payload sizes. No absolute optimum is claimed. Older readers cannot decode IDs 13–15.


## Container revision 2: embedded temporal index (v0.8)

Revision 1 is unchanged. Revision 2 uses the same GHX1 magic, u32 revision=2, block framing, codecs 0–19, footer and SHA-256 rules. Its manifest has exactly four keys: chart, blocks, notes, temporal. Temporal is an array containing exactly one three-element array per block, in physical block order. Each entry contains three JSON strings in finite JSON-number syntax: the minimum start timestamp, maximum start timestamp and maximum endpoint. Values are decimal-exact. The endpoint of a note with start t and sustain d is t+max(d,0). The index does not store individual notes, replace any record, or contribute to the verified note count.

Full validation independently decodes every record, checks integrity, ordering and counts and recomputes all three bounds for each block. Values compare numerically rather than by their string spelling. A valid manifest hash is not proof of correct bounds: the index is untrusted until checked. Revision 2 with zero blocks has an empty temporal array.

Reference writers reject temporal number tokens longer than 1 MiB, exponent magnitudes above 10^9, and endpoint additions of two nonzero values with a significant-digit alignment span exceeding 4096 decimal places (after insignificant trailing zeros are removed). This bounds resource use without rounding. The native JSON parser has additional existing acceptance limits. No change is made to the original numeric note bytes.

Verified temporal opening checks all blocks before serving queries. Trusted-index opening explicitly skips the initial full scan: it parses the manifest, verifies its hash and validates the index shape and ordering. Accessed blocks are still individually checked, including their actual temporal bounds. It cannot detect a false index that causes an unread block to be omitted, nor certify the declared global note count or all block hashes. Use verified mode for untrusted archives and record-list validation. Revision 1 falls back to a scan.

For a nonempty half-open window [a,b), a start query selects a<=t<b; an overlap query selects t<b and (a<=t or t+max(d,0)>a). A sustain ending exactly at a does not overlap. Zero or negative sustains are treated as point events for querying only; their stored values are unchanged. Output preserves archive order and duplicates. Empty intervals return nothing.

The reference encoder defaults to revision 1. Its --indexed flag emits revision 2, including in block-size optimization. The index command validates and upgrades an existing archive to a separate file by copying its compressed block region without recompression and rebuilding the manifest. The input must remain immutable during the operation. Old readers reject revision 2; v0.8 readers support both revisions. The original 64 MiB manifest cap became a configurable resource budget in v0.17. The persistent index adds physical overhead proportional to block count and timestamp spelling length; no constant-time opening or petabyte-scale validation is claimed.


## Codec 16 (v0.12)

See [binary predictive columns](BINARY.md) for the complete wire-format specification. Both GHX container revisions support codec 16 with a v0.12 reader. Older readers require v11-absolute or an earlier profile.


## Codec 17 (v0.13)

See [IEEE binary64 lexical columns](IEEE.md). Both container revisions support ID 17 with v0.13 readers. Older v0.12 readers require v12-absolute or an earlier profile.


## Codec 18 (v0.14)

See [residual plane entropy models](ENTROPY.md). Both container revisions support ID 18 with v0.14 readers. Older v0.13 readers require v13-absolute or an earlier profile.


## Codec 19 and optional compressed manifest (v0.15)

The [GHXZ envelope](CROSS.md) changes only the manifest storage for revisions 1 and 2. Physical block offsets and note records are unchanged.

### GHXD preset envelope

For revisions 1 and 2 the alternative GHXD tag selects the [fixed 352-byte dictionary](AUTOMATIC.md#metadata-compatibility). The stored payload is a u32 little-endian expanded length followed by exactly one zlib stream with FDICT set. Its DICTID is the big-endian Adler-32 `e8a87169`. Reject an absent or different dictionary ID, a dictionary-bearing GHXZ stream, a size mismatch or trailing bytes. Verify the SHA-256 of the stored payload before expansion. Apply the same stored and expanded byte budgets as for GHXZ.

Older readers can use a copy produced by `python ghx.py metadata source.ghx compatible.ghx` with the updated tools. Use `--plain` to force GHXE. Both conversions retain the original block codecs.


## v0.17 manifest resource policy

See [MANIFEST_BUDGET.md](MANIFEST_BUDGET.md). No wire format changes: GHXE length is u64; GHXZ expanded length is u32. Resource budgets are not intrinsic wire-format maxima.


## Codec 20 (v0.21)

See [CONTEXT.md](CONTEXT.md). The binary column directory extends codec
18 with local higher-order context subcodec 20. Prior directories do
not accept that subcodec. Existing container revisions and note semantics
are unchanged; v20-absolute selects previous block codecs.


## Codecs 21–22 (v0.22)

See [RAW_LZMA.md](RAW_LZMA.md). Codec 21 stores raw LZMA2, optionally
with the existing column transform. Codec 22 extends codec 20 with
bare raw LZMA2 as local subcodec 21. The existing revision numbers and
record semantics are unchanged. v21-absolute excludes the new IDs.


## Codec 23 (v0.23)

See [PATCHED.md](PATCHED.md). Codec 23 extends codec 22 with fixed-point
method 3 and IEEE method 4. All previous codec syntaxes remain unchanged.


## Codec 24 (v0.24)

See [COMPACT_DIRECTORY.md](COMPACT_DIRECTORY.md). Codec 24 changes only
the five-column directory framing. All local substream grammars match
codec 23. Prior IDs retain their original framing.


## v0.26 — multi-field context prediction

Codec 25 conditions numeric predictors on the current lane, optional
exact suffix and optional previous lane. It preserves all existing
record and integrity semantics. Absolute adds sixteen candidate modes;
v25-absolute excludes the new ID. See [multi-field specification](MULTIFIELD.md). Synthetic compression tests do not close real-chart or scale gates.


## v0.27 — shared preset models

Codec 26 adds eight immutable rANS models to the compact column
directory. Blocks remain independently decodable, with no external
model table or prior-block state. Absolute compares the new candidate;
v26-absolute retains the previous codec set. See [PRESET.md](PRESET.md). Archive-trained models, real charts, extreme-scale and security gates remain open.


## v0.28 — archive-trained statistical models

Experimental revision 5 and codec 27 store a shared bank of five
trained rANS frequency tables in the authenticated root. Python
train_models.py compares the entire candidate against its revision 4
source. The native reader supports independent block decoding using
the bank; native training/writing remains outstanding. See [TRAINED.md](TRAINED.md). No change to prior codecs or default writers.


## v0.29 — experimental section metadata pages

Revision 6 pages the section skeletons using a separate hashed directory.
Python direct pack and selective reading avoid materializing all sections;
full chart access and restore still materialize them. Native parity and
trained-bank integration remain outstanding. See [SECTION_PAGES.md](SECTION_PAGES.md).


## v0.29.2 — native section metadata writing

Native pack now accepts --section-rows to write revision 6 incrementally.
It verifies the exact section page sequence and ordered individual note
records before publishing. See [SECTION_PAGES.md](SECTION_PAGES.md). Combining trained models with section paging remains outstanding; no new revision or codec is introduced.


## v0.30 — combined section paging and trained models

Experimental revision 7 combines the existing section pages and shared
trained model bank. Python train_models.py accepts revision 6 sources
and selects by complete file size. Native reading and Python global
section/training search are supported. Native training remains pending.
See [COMBINED.md](COMBINED.md). No new codec or change to earlier revisions.

## Codec 35 (v0.78 development)

See [RECORD_DICTIONARY.md](RECORD_DICTIONARY.md). Ordinary block codec 35 adds an exact dictionary of full records or notes with an explicit fixed-width ID for every record, followed by ordinary byte compression. Earlier wire IDs and container revisions are unchanged. Older readers cannot decode ID 35. The absolute profile may select it; v38-absolute excludes both 30 and 35. Production encoder/decoder integration pending CI certification.

## Codec 40 (v0.89 candidate, promotion branch only)

Binary exact-record rANS per [BINARY_SYMBOL_ENTROPY.md](BINARY_SYMBOL_ENTROPY.md). Only two distinct full section+note keys; each original note is processed individually, with no count-only singleton or repeat opcode. Absolute may choose the codec only for a strictly smaller payload. Historical profiles remain unchanged. No container revision increment; older readers cannot decode ID 40. The candidate must pass the Linux/Windows production gate before merging.
