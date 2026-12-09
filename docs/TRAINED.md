# Experimental revision 5 — archive-trained models (v0.28)

The goal is to share byte-frequency tables across independently
decodable note blocks, without aggregating, synthesizing or omitting
any note. Revision 5 uses the same compact physical blocks, page
directory and root envelope as revision 4. File header revision is
5 and footer magic is GHP5. Exactly one extra root key, "models",
contains five arrays of 256 positive integer frequencies, each summing
to 4096. The five arrays correspond to the section, time, lane,
sustain and suffix columns. Root SHA-256 covers these tables. No
external model file or previously decoded block is required.

## Codec 27

Only revision 5 may contain block codec 27. It uses the original
predictive five-column transform (codec 4–6), with independent
byte compression per column. Begin with a canonical unsigned LEB128
row count. Then five descriptors, each with a byte subcodec (0 stored,
1 zlib, 27 trained rANS), a canonical unsigned LEB128 expanded
length, and (only if subcodec is nonzero) a canonical unsigned
LEB128 stored length. Concatenate the five payloads in column order.
Lengths satisfy rows <= expanded, 0 < stored <= expanded, and
24 + sum(expanded) <= 8 MiB. All bytes must be consumed.

Local subcodec 27 is codec 9 rANS with the table supplied by the
root for the corresponding column, not stored in the payload. Begin
with four little-endian bytes of rANS state, then renormalization
bytes. Decode exactly the declared number of bytes, consuming the
complete stream and requiring the final state 2^23. The standard
inverse column grammar and raw-record SHA-256 checks remain. No
whole-note reference or multiplicity instruction is introduced.
Other block codec IDs remain unchanged. The ordinary standalone
decode_block API intentionally cannot decode 27 without a model bank.

## Training and selection

The standalone Python train_models.py accepts a validated revision 4
archive. In a bounded-memory first pass, count the byte symbols in its
five predictive columns, skipping blocks exceeding the transformed
size limit. For each column histogram h, start each frequency at
1 + floor(3840*h[b]/sum(h)). Distribute the remainder to the largest
fractional remainders (ties by increasing byte symbol). Empty
histograms use uniform frequencies 16. In a second pass, encode each
column with the shortest of stored, zlib, or trained rANS. Compare
the resulting complete codec 27 payload with the original payload,
retaining the original on ties or unsuccessful transformation.
Recompute offsets, page hashes and root. Verify independent full
ordered record digest, note count, and chart metadata before publishing.
Check source SHA-256 before and after the operation.

The default chooses the smaller of the original revision 4 and the
complete revision 5 candidate, including the bank and changed index
sizes. --force retains the experimental candidate even when larger.
No result is claimed smaller than a globally optimal independently
compressed archive; only the two actual complete files compete.
The training pass does not rerun Absolute for each block. This is
one fixed predictive transform and one model per column, not a fully
optimized clustering or adaptive trained compressor.

    python ghx_paged.py pack chart.json base.ghx --profile absolute --compact-blocks
    python train_models.py base.ghx trained.ghx
    python ghx_paged.py verify trained.ghx
    ghx-native validate trained.ghx
    python ghx_paged.py restore trained.ghx flat.ghx

The native reader supports revision 5, including selective block and
temporal access. Native training/writing is not implemented. Python
restore reconstructs model-dependent blocks using stored or zlib
payloads before removing the bank. Reframe rejects revision 5 to
avoid silently discarding the bank. Training requires revision 4;
flat archives must first be converted to paged and reframed to 4.
Existing writers and defaults remain unchanged.

## Validation

    python -m unittest discover -s tests -p test_trained.py -v
    python trained_benchmark.py --notes 20000
    python trained_benchmark.py --notes 800 --profile absolute

Tests cover histogram normalization, strict rANS termination, forced
trained blocks, root bank tampering with recomputed hashes, readback,
selective access, exact fallback and restoration. Synthetic benchmarks
compare existing full-file compression with the trained candidate and
report both candidate and selected size. The forced stored baseline is
a conformance fixture, not evidence of improvement over Absolute.
The native conformance suite exercises revision 5 Python-generated
archives. A real-chart corpus, larger-scale experiments, native
training, metadata scalability and release audit remain outstanding.

## v0.28.1 corrections and research

See [REGIONAL_RESEARCH.md](REGIONAL_RESEARCH.md) for the validator correction,
exact restoration verification, and the bounded multi-bank cost study.
No new wire revision is introduced by this experiment.


## v0.30 — combined section paging and trained models

Experimental revision 7 combines the existing section pages and shared
trained model bank. Python train_models.py accepts revision 6 sources
and selects by complete file size. Native reading and Python global
section/training search are supported. Native training remains pending.
See [COMBINED.md](COMBINED.md). No new codec or change to earlier revisions.
