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

## Measured v0.75 automatic 1M result

Run 48661300335 succeeded (Linux, mixed, fast, four workers, 1 MiB targets). Source 16227360 bytes; direct rev6 5719670; resumed rev6 5719061 (5.719061 B/note); GXST 28230686; GXSI 2454. Sampled native peak RSS 30552064 bytes; sampled workspace logical peak 89862225 bytes. Direct pack 1.482179 s; independent Python validation 9.078796 s. Stage killed 0.307778 s, resumed 1.504689 s; checkpoint init 0.496811 s; packing killed 1.309718 s, resumed 2.142848 s; finalize 1.404662 s; final independent validation 8.922258 s. Both kills recovered 340955 notes / 9 chunks. Exact ordered SHA-256 4529e6ae6cf7bce1605937ea71c3b576047eff2afefc8140c5cc936bf38f3770. Single synthetic observation; 10M/100M not run.
