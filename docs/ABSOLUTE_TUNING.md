# Native Absolute codec tuning (v0.76 development)

The native Absolute encoder retains every pre-v0.76 candidate including
codec 30 and additionally tries Zstandard levels 12 and 15 on raw and
filtered streams, and four raw LZMA2 lc/lp/pb combinations on streams
at most 256 KiB. Existing codecs 7, 8 and 21 and their wire grammars
are used; LZMA2 properties are embedded in its standard stream.
Each winning candidate must decode to the exact source bytes. Historical
profiles and Python encoder are unchanged. Extra candidates can increase
CPU cost; payload selection never worsens for a fixed raw block and
identical baseline environment. This does not guarantee every adaptive
multi-block archive will shrink. No new note representation or count
substitution. No gain claimed until measured.

Native test compares baseline and tuned candidates on five deterministic
4000-note fixtures, constructs complete single-block archives and checks
both Python inverses, independent archive validator and native record
output. Prints actual bytes, selected codec, digest and total test time.
CI Linux/Windows pending. Run with a larger note count for controlled
block experiments within the 8 MiB raw block limit. This benchmark does
not certify real chart performance or large-scale absolute compression.
