# v0.132 — bounded deeper generic compression research

This experiment compares three/four-layer ordinary byte codec chains
with the tuned one/two-layer baseline of v0.131. No new GHE mode is
defined or written. Inputs are already packed individual ID bytes.
The search is bounded to 98304 input bytes and maximum depth four.
It tries the default and shortest tuned first stream of each of the
six existing codecs (deduplicated per codec), then default settings
for all different adjacent outer codecs. Each step must strictly
reduce its complete framed footprint before the chain is extended.
This is a finite search, not an exhaustive search over all possible
parameter choices, codecs or chains. It does not test same adjacent
codec repetitions or temporarily growing intermediate streams.

Footprint includes the actual one-byte existing mode for raw/single
and mode plus four-byte intermediate length for pairs. For hypothetical
deeper chains the cost is one escape mode byte, one depth byte, one
codec byte per layer, and four bytes per intermediate length. This
cost model is not a new on-wire grammar. Intermediate extents must
strictly shrink and remain inside the input budget. The selected
candidate and every surviving three/four-layer candidate are inverted
and compared exactly to the original bytes. No count-based note
expansion, replay, or other chart grammar is introduced.

## Actual local results

The complete GitHub checkout was still unavailable because DNS
resolution failed. The local harness reproduces the six existing byte
encoder, inverse and selector functions, using system libraries and
Python 3.13.5. Two new unittest methods passed (bounds and framed
selection/inverse tests). Ten synthetic pages, 65536 individually
packed IDs per page, 655360 IDs total. Sizes include component framing
only, not dictionary, page directory, block or archive overhead.

| Fixture | Tuned baseline bytes | Selected bytes | Best surviving depth 3 bytes |
|---|---:|---:|---:|
| identical | 13 | 13 | - |
| alternating | 13 | 13 | - |
| binary rare | 86 | 86 | - |
| binary uniform | 8193 | 8193 | - |
| cycle 4 | 13 | 13 | - |
| rare 17 | 218 | 218 | - |
| uniform 256 | 65537 | 65537 | - |
| rare 1024 | 1354 | 1354 | 1480 |
| mixed 256 | 33083 | 33083 | - |
| rare 4096 | 2835 | 2835 | 3013 |

Candidate counts at depths 1/2/3/4: 104/435/345/130
(total 1014; 475 at depth >=3). Strictly shrinking
framed steps: 87/69/26/0. All 26 surviving deep candidates
were inverted exactly, even though none beat the baseline.
None of the 130 depth-four trials improved their parent.
These counts exclude the internal parameter trials and the
baseline selector. Ten local runs took about 2.95 s total
on this harness; no general speed guarantee.

The result does not prove deeper generic compression can never
help. It establishes no benefit on the tested corpus with this
bounded search and framing model. Keep existing codecs and
decoders unchanged. Previous 50-byte GHE6 payload minimum
unchanged. Further effort should prioritize physical archive
overhead, not mandatory deeper layering.

Tested/published blob IDs:
- deep_explicit_compression_research.py 9bda306626a658c688ab74b4cf093ba5f19bc553
- deep_explicit_compression_benchmark.py fdca71cdf861e7d19f2ff05b0df6d370901172cc
- tests/test_deep_explicit_compression.py 390e0ddb7fa8c3b304701327ae11fdfcd84c6790

Reproduce on the real repository with native codec dependencies:
    python -m unittest discover -s tests -p test_deep_explicit_compression.py -v
    python deep_explicit_compression_benchmark.py

The dedicated workflow now includes both commands. Runs
48994743206 and 48994743263 were queued at inspection, as
were the previous tuned and complete archive gates. No local
full-repository test, whole-file size improvement, production
promotion, external approval, or engine/fork change claimed.
