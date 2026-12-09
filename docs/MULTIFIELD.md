# Codec 25 — multi-field context prediction (v0.26)

The codec keeps the same five independent columns, order, record count,
numeric lexemes and exact suffixes as codec 19. It never uses whole-note
references, multiplicities or procedural generation. The only change
to the payload grammar is the interpretation of the mode byte and
the predictor context; the byte compression directory and permitted
subcodecs (0,1,2,3,7,9,12,13) are unchanged.

The mode byte is 0..15:
- bit 0: timestamp prediction order 1 or 2;
- bit 1: sustain prediction order 0 or 1;
- bit 2: include all exact suffix bytes (type and other additional fields);
- bit 3: include the previous lane's hash.

The section and lane predictor grammars are unchanged. Each row has an
explicit section, lane, timestamp, sustain and suffix token in the
respective columns. Decode the lane and suffix tokens first, then use
them to select the timestamp and sustain predictor. All rows remain
in physical order. The suffix is not interpreted as JSON for hashing;
the enclosing record is still validated normally.

There are 256 context slots, each with a separate timestamp and sustain
Predictor, initialized to zero per decimal scale as in codec 19.
Previous-lane hash P starts at zero. For each row, form a byte sequence:

    exact lane token
    + (0xff followed by exact suffix, if bit 2 is set)
    + (one byte P, if bit 3 is set)

Suffix includes its initial comma if present. Start h=2166136261.
For each byte b, set h=((h XOR b)*16777619) mod 2^32.
Then apply:

    h = h XOR (h >> 16)
    h = (h * 0x85ebca6b) mod 2^32
    h = h XOR (h >> 13)
    context = (h XOR (h >> 8) XOR (h >> 24)) AND 255

After choosing the context, update P from the current lane's exact
bytes using codec 19's polynomial hash, initialized at zero and reduced
modulo 16 after each byte. Both predictor banks update exactly as before.
The existing literal fallback preserves arbitrary supported numeric
spellings and does not update a fixed-point predictor. Context collisions
affect compression only, not decoded bytes. No external dictionary,
context table or additional per-row context symbols are stored.

Codec 19 retains its original 16-slot lane-only hash and modes 0..3.
Codec 25 is a new ID, not a change to codec 19. All previous codecs,
container revisions and integrity checks remain available.
The previous candidate set is selected with profile v25-absolute.
Absolute also tests all 16 codec 25 modes; the winner must have a smaller
complete block payload and reconstruct the exact original bytes.
This is a finite search and adds CPU work, especially for large blocks.

## Validation

    python -m unittest discover -s tests -p test_multifield.py -v
    python multifield_benchmark.py --notes 2000
    python multifield_benchmark.py --notes 2000 --native build/native/ghx-native

The benchmark uses two deliberately conditioned distributions (lane
plus type, lane plus previous lane) and an irregular control. Each
fixture has explicit records, and the complete unindexed files are
compared with supported THR representations. Unordered timestamps in
the conditioned fixtures are intentional and preserved; they are
synthetic stress tests, not representative gameplay or real-chart
certification. No external list eligibility is asserted.

The initial development commit used a 64-slot polynomial hash. Before
release, it was replaced with the above 256-slot mixed hash to reduce
systematic collisions. Those preliminary codec 25 streams are not
compatible with the final experimental grammar; recreate them with
the current implementation. No prior published codec IDs are affected.
