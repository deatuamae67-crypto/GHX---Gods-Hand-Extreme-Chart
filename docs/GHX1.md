# GHX1 — draft binary specification (v0.1)

Status: experimental; format identifier GHX1, version 1. Not yet approved by any record list. All integers in the container are unsigned little-endian. Offsets refer to physical byte positions. No implicit note generators, note-count multipliers, nested archives, or cross-block aliases exist in this version.

## Logical chart

The initial interchange model is a Psych-style JSON object containing song.notes, an ordered array of section objects. Each existing sectionNotes array is represented by its original sequence of note arrays. Each record contributes exactly one note, including when two records are equal. Fields beyond the first three note fields are retained. The rest of the JSON document is retained in the manifest, with sectionNotes arrays replaced by empty arrays. An absent sectionNotes key remains absent. Duplicate JSON object keys and non-finite numbers are rejected. Numeric values are parsed as integers or exact decimals, not binary floats. Whitespace, numeric spelling, and original file bytes are not guaranteed to round-trip; JSON value and note sequence equivalence are the contract.

## Layout

- File header: ASCII GHX1, followed by u32 version (1).
- Zero or more independently coded blocks, in original note order.
- Manifest: UTF-8 JSON.
- Fixed 52-byte footer: ASCII GHXE, u64 manifest offset, u64 manifest length, 32-byte SHA-256 of manifest bytes. No bytes follow the footer.

Block header (52 bytes): ASCII BLK1, u8 codec, three zero reserved bytes, u32 record count, u32 uncompressed byte count, u32 stored byte count, 32-byte SHA-256 of the uncompressed block. The payload immediately follows.

Uncompressed block: concatenated records. Each record is u32 section index (zero-based), u32 JSON payload byte count, and exactly that many UTF-8 bytes encoding one JSON note array. No padding. Every declared record must be consumed and no unparsed bytes may remain. Section indices must be nondecreasing across blocks. A note must belong to a section with an explicit sectionNotes array in the manifest. The first three fields are numeric time, integer lane value, and numeric sustain length. Additional fields are preserved unchanged as JSON values.

Codec IDs: 0 stored; 1 zlib-wrapped DEFLATE; 2 bzip2 stream; 3 XZ (LZMA2). Exactly one stream per block; concatenated streams and trailing bytes are invalid. The compressor may pick any supported codec per block, always preserving the decoded bytes. Reference profiles fast (stored, zlib), balanced (also bzip2), max (also XZ). Codec settings are encoder policy, not format semantics.

Manifest object has keys chart (the JSON skeleton), blocks (array of physical block offsets), notes (integer total). Offsets must be contiguous and in ascending order, starting at 8 and ending at manifest offset after the final block. The header counts and manifest total are not proof of actual note count: validate decoded records and hashes. SHA-256 detects corruption, not authenticity.

## Resource policy and access

Reference implementation caps raw/stored blocks at 8 MiB each, individual note payloads at 1 MiB, metadata at 64 MiB and XZ decoder memory at 128 MiB. Default encoder block target is 1 MiB. Decoder must enforce limits before allocating or decoding. CLI validation/export uses an explicit maximum number of decoded notes (default 10 million). Output is streamed; no expanded temporary chart is required. Block offsets allow selective decoding but a timestamp index, C++ runtime, editor support, and arbitrary-precision on-disk indexing are future work. Physical offsets and per-block/section fields in v1 are deliberately finite.

## Validation

Full validation checks framing, manifest hash, every block hash, record count, section membership and ordering, and exact end-of-stream. For equivalence to a source, independently enumerate the source notes and compare the normalized JSON metadata and each ordered record. Identical notes are not coalesced. The reference verify command checks source equivalence. The separately implemented validate_ghx.py checks structure and independently enumerates every decoded record; it does not verify equivalence to a source file.
