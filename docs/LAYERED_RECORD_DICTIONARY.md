# v0.84 — explicit-bit, layered compression and direct access research

## Target and complexity

The ideal explicit ID stream is one bit per note when a block has at
most two distinct exact complete record keys. No zero-width singleton
encoding, run counts, generated records or note multiplicities. For
more than two keys the fixed-width cost is max(1, ceil(log2(K))); the
dictionary and any separate section values are additional information.
An unbiased random binary sequence cannot in general be compressed
below one bit per symbol without loss. Real chart times and other
fields may require much more information. Entropy is data-dependent.

Always report complete file size in bits per original explicit note:
8 * physical_bytes / independently_decoded_note_count. The prior
100k identical-note native Absolute result was 412 bytes, or 0.03296
bits/note including archive framing. This synthetic result is not a
prediction for arbitrary charts.

A whole-chart encoder, full verification and traversal must process
N records, so require at least linear work in N. The decoder need not
write an expanded file. A fixed-size page index can provide constant
number of directory reads for ordinal access under a bounded machine
model. Variable block counts instead need a rank/select index or
prefix search. A time-range query may require logarithmic lookup plus
output-sensitive work and is not universally constant time. Cold
access incurs the cost of bounded byte-layer decoding and dictionary
loading, plus storage latency. Cached direct ID access uses fixed
arithmetic and one dictionary lookup; returning a variable-length
note costs proportional to its length. A global constant-access
index and native integration are still outstanding.

## Experimental tag 39

Use the existing codec-35 exact dictionary body in either mode.
The hypothetical frame is <BBBII>: mode, inner codec (0 = identity),
outer codec, body length, intermediate length, followed by compressed
bytes. Nonzero byte codecs: 1 DEFLATE, 2 bzip2, 21 raw LZMA2.
The inner stage and outer stage must strictly shrink their input;
each decoded extent is bounded and both inverses check termination,
counts, exact record order, dictionary validity and padding. No
unbounded nesting. All ordered pairs of the three byte codecs and
one-stage candidates compete; the first stage must shrink, so this
is a finite heuristic, not exhaustive compression optimality.
Whole-file accounting uses existing rev4/grouped rev4 counting sinks
and retains the actual ordinary Absolute baseline when smaller.
No official codec or revision is introduced.

DictionaryView exposes block-local ordinal access without materializing
the note sequence. It first decodes bounded generic byte layers and
parses the dictionary, then extracts the fixed-width ID at index i.
It is intended for already verified blocks; it is not a substitute
for full structural validation or authentication. The view is Python
research only; no native engine integration yet.

## Validation

Tests cover one/two/three exact keys, every ordinal, invalid ordinals,
layer truncation, corruption, declared extent and both inverses.
The benchmark compares native Absolute with the hypothetical complete
layered archive for identical, skewed binary, uniform random binary
and irregular fixtures at multiple block targets. Source ordered
SHA-256 and actual count must match. It reports complete bits/note,
packing time and research time. CI pending.

Future work: compare more entropy coders and transforms under bounded
search; optimize fixed-note-count pages and authenticated direct ordinal
index; quantify cold/cached random access latency and throughput; measure
RAM and disk traffic at large scale. No record-list eligibility claim.

## v0.85 — explicit-note objective and stage metrics

One bit is a target, not a universal bound on the final average.
A distinct nonempty binary codeword per note needs at least one bit.
Sub-bit average representations require exploiting redundancy across
symbols (e.g. arithmetic/ANS coding); that is already lossless
compression, even before a general-purpose byte codec. A zero-width
singleton or count-only representation is not an allowed substitute.
Do not implement note multiplicities or procedural generation.
Any proposed entropy representation must process each original symbol,
preserve exact ordinal order, verify the complete independent decoded
record digest and keep separate reporting of explicit-symbol encoding,
empirical entropy, and total physical archive size. External eligibility
of dictionary and entropy representations remains unassessed.

The v0.84 CI run 48856048437 passed. Best actual native Absolute sizes
(20k/100k notes): identical 381/392 B, skewed binary 709/1828 B,
uniform binary 2881/12883 B; irregular 20k 33214 B. Tag 39 improved none
of these complete-file comparisons. Do not promote it on this evidence.

The benchmark now reports fixed-width joint-key ID bits per note,
dictionary bytes, body bits per note including padding and dictionary,
and empirical zero-order entropy per note, separately from complete
physical bits per note. The empirical estimate omits model/framing
costs and is not an achieved size or a universal lower bound for
context-aware coding. These new metrics are pending validation.
