# Native pipeline scale and process interruption benchmark (v0.75)

    python native_pipeline_scale.py --native build/native/ghx-native --notes 1000000 --report scale-1m.json

Requires reference codecs and psutil==7.0.0. Default automatic CI runs
1M mixed notes; 10M/100M manual dispatch options subject to resources.
Direct rev6 and native schema-2 staged rev6 use the same profile,
layout, block target and workers; GXSI chunk boundaries can differ.
Every explicit note is written and independently hashed at generation.
The driver kills actual live native children during staging and packing
after observing partial committed state, waits for exit, removes only
its stale lock/unpublished candidate, and resumes. Failing to observe
a partial live process fails the test. Independent Python validation
checks both outputs against the original ordered digest. Python is the
benchmark driver, not a dependency of native packing. Use --no-crash
for short smoke runs. Patterns mixed/stacks/identical and profiles
fast/balanced/absolute are selectable. Default fast, 4 workers, 1 MiB
chunks and blocks.

Report includes phase wall times, sampled native child RSS (10ms
nominal; Windows peak working set if available), sampled logical
workspace file lengths (200ms nominal), final sizes, bytes/note,
checkpoint sizes and ordered digest. Observed lower bounds on peaks,
not hard RSS or allocated disk limits; unlinked/external temporary
files and Python memory excluded. Free space precheck is an estimate.
No timing threshold. Complete report only after both outputs verify.
Process termination is not a storage power-loss simulation.
No certification of 10M or 100M before successful runs. CI pending.
