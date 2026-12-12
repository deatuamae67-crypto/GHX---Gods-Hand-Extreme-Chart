# v0.131 — optional tuned generic compression

This encoder-only search changes no existing GHE mode or GHXO version.
It retains the original byte selector as a candidate, replacing it only
on strict component-size improvement. It tries 31 single-stream
configurations (25 additional to the six defaults): zlib and raw
DEFLATE strategies, bzip2 levels, raw LZMA2 presets and literal/position
settings with the existing 64 KiB dictionary, Zstandard levels and
Brotli quality/window settings. It then tries the existing default
outer codecs over the shortest single stream of each inner codec,
using the existing strictly shrinking two-layer representation and
including its four-byte intermediate extent. It is not exhaustive
over all parameter/layer combinations. Every selected component is
decoded and compared byte-for-byte before return. No new note grammar,
repeat command, dictionary reference between blocks, or decoder
change. The original source occurrence serialization is unchanged.

Tuning is limited to components up to 98304 uncompressed bytes.
Larger components retain the standard search. This is a search-size
limit, not a total encoder memory/time cap. The default remains
standard; use compression_search='tuned' in the explicit page
selector or GHXO builder, or --compression-search tuned in the
existing archive benchmark. The existing per-search cache remains
scoped to one fixed codec configuration.

## Local measurements

A standalone local harness reproduced the existing byte encoder,
decoder and selector functions from the fetched repository source,
using Python 3.13.5, system zlib, bzip2, liblzma, libzstd and Brotli.
The complete repository could not be cloned because DNS resolution
of GitHub failed. Three new component unittest methods passed using
that harness: all six modes with alternative parameters, exact
inverse, deterministic selection, strict size improvement, tie
preservation, oversized search fallback and invalid bounds.
The new selector and test files match the published Git blobs:
- tuned_explicit_compression.py 0ef34b0ba2681b6071c2b51c3579566793127bcc
- tests/test_tuned_explicit_compression.py 2cca440c2bb3c006b91e7df496d889bd557d59dd

Eight synthetic packed ID pages, 65536 individually packed slots
per page. These are stored byte-codec component lengths, excluding
the page mode byte, dictionary, header, indexes and outer archive.
All selected byte inverses matched the original packed sequence.

| Fixture | Raw ID bytes | Standard B | Tuned B | Selected mode |
|---|---:|---:|---:|---:|
| identical | 8192 | 12 | 12 | 6 |
| alternating | 8192 | 12 | 12 | 6 |
| rare binary | 8192 | 107 | 85 | 6 |
| uniform binary | 8192 | 8192 | 8192 | 0 |
| cycle 4 | 16384 | 12 | 12 | 6 |
| rare 17 | 40960 | 234 | 217 | 5 |
| uniform 256 | 65536 | 65536 | 65536 | 0 |
| rare 1024 | 81920 | 1353 | 1353 | 83 |

Two improvements, six ties. Rare binary reduced 20.56%; rare 17
reduced 7.26%. Single local timings for those two components:
0.01029 to 0.06465 s and 0.02233 to 0.17136 s respectively.
This confirms extra encoder cost in those cases; not a general
speed claim. No new complete-payload or archive minimum measured.
The prior 50-byte GHE6 synthetic payload result is unchanged.

Reproduce with repository dependencies available:
    python -m unittest discover -s tests -p test_tuned_explicit_compression.py -v
    python tuned_explicit_compression_benchmark.py

The new profile test checks full payload size and every occurrence
against the source across GHXO v3/v4/v5 selection policies. The
full archive workflow also exercises native ordinal parity for
the tuned option. Those integration tests were configured but
not run locally. CI runs 48992989855 and 48992994121 queued at
inspection; earlier complete archive workflows likewise queued.
No production promotion, external approval, engine or fork changes.
