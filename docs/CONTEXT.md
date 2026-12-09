# Codec 20 — higher-order context interpolation (v0.21)

The goal remains smallest practical lossless chart archives with each
individual record preserved. Codec 20 uses the existing codec 18 binary
column directory and numeric modes 0..3. Its only syntax extension is
local subcodec 20 for byte streams, both in the outer column directory
and within mode-3 residual planes. It is not a recursive block codec:
subcodec 20 always means the raw range-coded context stream specified
below. No other block codec or directory allows this subcodec. Existing
section, time, lane, sustain, suffix and exact decimal rules are unchanged.

## Model

Each stream begins with all state zero, history H=0 and length L=0.
Maintain separate zero/one count tables for orders 0..5. Order zero has
256 entries; each higher order has 65536. Each entry consists of two
unsigned byte counts, initialized to zero. Total count-table storage is
655,872 bytes. The tables are deterministically updated; no model table
is stored in the wire stream. There is no note-level repeat instruction.

Encode each byte most significant bit first, with binary prefix P initially
1. For each bit, activate orders 0..L, with L=min(5, number of complete
prior bytes). The order-zero key is P. The order-one key is
((H & 255) << 8) | P. For orders j=2..L, define:

    x = H mod 2^(8*j)
    key = ((x*0x9E3779B185EBCA87 + P*0xC2B2AE3D27D4EB4F) mod 2^64) >> 48

Contexts may collide; collisions share counts without changing losslessness.
Start the bit probability p at 2048, then for each active order in increasing
order interpolate using its zero and one counts z,o:

    p = floor((4*p + 4096*z)/(4+z+o))

Clamp the final p to 1..4095. This is a fixed four-pseudo-observation
backoff mixture: when a longer context has no observations, it retains the
shorter-context probability. Use the existing codec 13 binary range
coder arithmetic, initial range and five-byte termination, substituting
this probability model. The same strict byte consumption, interval and
terminal code checks apply.

After coding/decoding a bit b, for each active entry, if z+o>=64 replace
both counts with floor((count+1)/2). Then increase z by 1-b and o by b.
Set P=2*P+b. Once eight bits have been decoded, the byte equals P-256;
update H=((H<<8)|byte) mod 2^40 and L=min(5,L+1). Exactly one bit decision
is made per input bit. There are no external dictionaries or generated
notes. Stored and expanded lengths must satisfy the existing directory
limits. The higher-order stream itself never nests another codec.

## Encoder policy

Absolute keeps all v0.20 candidates and additionally tries the binary
directory with higher-order substreams. Python and native implementations
may differ in the earlier candidate search policies. New model candidates
are limited to byte streams of 32..16384 bytes, and residual planes of
32..4096 bytes; these are encoder CPU policies, not wire limits.
The decoder accepts the existing bounded expanded stream lengths.
Each substream competes with the prior byte codecs; an overall codec 20
candidate is selected only when smaller than previous full payloads and
exact reconstruction succeeds. Thus at identical fixed block boundaries
Absolute cannot increase stored payload size compared with v20-absolute.
The archive-wide optimizer still compares actual total bytes across
different layouts and segmentation strategies. This is a finite search,
not a theoretical compression optimum.

Use --profile v20-absolute to freeze the prior set of block codec
candidates (IDs 0..19); layout and metadata compatibility are separate.

## Validation and benchmark

```sh
python -m unittest discover -s tests -p test_context.py -v
python context_benchmark.py --notes 3000
python context_benchmark.py --notes 3000 --native build/native/ghx-native
```

The initial column-only implementation reduced a 3000-note synthetic
higher-order dependency fixture from 608 to 519 bytes (14.64%), a mixed
fixture from 5902 to 5901 bytes, and retained a 279-byte regular fixture.
These are measured complete indexed flat files, including compressed
manifest, not estimates of arbitrary chart compressibility. The later
revision also allows context substreams in IEEE planes. Its separate
conformance tests force the new subcodec in both positions and ensure
older codec directories reject it. See CI for exact revision results.

The new search adds CPU cost; it does not replace the previous codecs.
This version does not claim certification on real record-list charts.
Engine integration and external list review remain deferred until the
standalone format is complete.
