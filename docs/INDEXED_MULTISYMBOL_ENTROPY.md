# v0.100 — indexed multialphabet entropy research

Experimental tag 45 extends the indexed entropy design to an alphabet
of 3..256 exact (section, note bytes) record symbols. Each original
record contributes one rANS coding transition. Duplicates and order
remain exact. No multiplicity, repeat opcode, or procedural generation.
The tag is not registered with production readers or GHXO v2.

The stored payload is <II> stride and body length, the exact stored
tag-41 entropy body (without its 5-byte outer frame), followed by an
adaptive column index. Allowed strides: 256, 1024, 4096. Checkpoint count
is floor((rows-1)/stride). Nonempty tables contain state, stream byte
offset minus four, and previous-symbol context modulo number of models
(only when there are four models). A context checkpoint therefore needs
only two bits before column compression, even with 256 distinct keys.
For one model, omit the context column. Each column uses the existing
tag-44 metadata-only absolute/minimum/affine/dictionary representation.
No outer byte codec over the indexed body.

A dense slot table (up to 256 KiB for four 16-bit models) gives direct
symbol selection. Checkpoint construction uses cumulative binary search
instead. Full streaming verification checks each checkpoint, exact
record extent and SHA-256, canonical first-use order, normalized
frequencies, and terminal entropy state without materializing the
decoded record sequence. The independent tag-41 inverse is used during
candidate validation to compare the original record bytes. The view
requires verification before queries and disables lookup after failed
verification. It owns bounded compressed bytes. Fixed-stride lookup
performs at most stride transitions independent of total record count;
initial verification is linear and returned byte length is output-
sensitive. This is a Python prototype; no native tag-45 or global
integration, no production promotion and no engine modification.

The CI gate tests 3, 17 and 256 keys, invalid input, exact random and
boundary ordinals, and a skewed three-key sub-bit payload. It measures
actual block-payload bytes and verified lookup costs on 20k/100k
ternary-skewed, vocabulary-64, context-64 and uniform-256 fixtures,
including all checkpoint and dictionary bytes. It compares with the
unindexed best tag-41 payload and the stored-body baseline. Full
archive accounting and native performance are still outstanding.
At inspection GHXO v1 CI passed; codec-40 post-merge, GHXO v2 and the
native ordinal/mapped gates were queued. No new measured tag-45
compression result is claimed before CI.
