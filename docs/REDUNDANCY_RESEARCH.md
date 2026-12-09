# Explicit-note redundancy research (v0.46)

Every input fixture writes every individual JSON note and updates an
independent ordered record digest. No run count, note alias, procedural
generation instruction or whole-note substitution is written in GHX.

Two experiments are separated:
1. Existing-codec focused selection: stored/DEFLATE fast baseline,
   Zstandard and raw LZMA2 on raw and predictive-column bytes.
   Output is a real revision 8 archive, not a new codec.
2. GXR0 research-only outer byte envelope: bounded independently compressed
   chunks of an already valid GHX archive, with per-chunk SHA-256 and
   whole original SHA-256. Restore returns the original GHX bytes exactly,
   then the independent validator checks every note. This is not a new
   GHX revision, and does not provide direct random note access.

All overhead is charged (including 16-byte header, 41 bytes per chunk,
44-byte footer). The benchmark compares complete files; the outer
candidate is not adopted by the production optimizer. The focused
candidate is compared with fast and trained baselines, plus Absolute
on the small fixture only. Fast and focused have different directory
framing; results measure complete layouts, not isolated codec gains.
100,000-note experiments are synthetic and not proof of trillion-note
performance. No claim is made about GHX beating GHB/GHC/GHN.

    python redundancy_benchmark.py --notes 1500 --block-targets 65536 --chunk-widths 65536
    python redundancy_benchmark.py --notes 100000

A smaller GXR0 result is merely evidence for further research. Before
production adoption, require cross-language inverse, compatibility,
security testing, and selective-access design or explicit tradeoff.
