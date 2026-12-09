# Corpus and scale audit

This stage does not introduce new codecs. It provides reproducible
evidence for the outstanding real-chart and extreme-scale release gates.

    python corpus_audit.py chart.json --profiles fast absolute --block-targets 262144 1048576 8388608 --max-notes 10000000
    python corpus_audit.py chart.thr --part 0 --profiles absolute --max-notes 10000000
    python corpus_audit.py chart.json --native build/native/ghx-native --no-thr
    python extreme_scale.py --notes 1000000 --train
    python extreme_scale.py --notes 5000000 --train --workdir /path/to/large/disk

Use local files and choose a note budget explicitly for very large
charts. No automatic uploads or engine changes. The audit never
modifies a source and checks its SHA-256 before and after the operation.
Candidates are temporary files; only reports are printed. The input
format must be supported Psych JSON or numbered TBL v1 THR. THR part
selection is explicit; original multi-part container size is not
treated as a like-for-like comparison.

For each tested profile and block target the audit packs a flat
archive, converts to paged revision 3, reframes to revision 4,
and writes a forced revision 5 candidate. The CLI also tests direct
revision 6 section-paged archives and forced revision 7 trained archives
for `--section-targets` (default 128; supply the option with no values to
disable). All full candidate sizes are measured, including losing trained
candidates. For THR, the selected part is reconstructed to temporary JSON
and verified against the source before section-paged packing. This path
still uses a flat archive and materializes chart metadata; it is not the
large-metadata streaming benchmark. Each candidate is
independently validated and its ordered raw-record digest matched
against the source record stream. Chart metadata is compared without
rounding. Optional native validation additionally streams the native
records output into SHA-256; it does not collect all records in RAM.
The best candidate is the smallest full tested file, not a proof of
global compression optimality.

THR export uses the same source records and checks each decoded note,
section, exact numeric value (including the sign of zero where available),
duplicates and metadata. JSON numeric token spelling is not a THR
requirement because THR is a binary numeric representation. A rejected
or metadata-changing THR export is marked non-comparable with the
reason, not assigned a fictitious size or interpreted as proof that
all THR implementations lack the feature. JSON size includes input
whitespace; report this when interpreting ratios. The existing THR
subset and limits still apply.

The scale harness explicitly writes each generated note, independently
hashes each record during generation and compares all decoded records
after direct revision 4 packing. Optional training is separately measured.
Memory reporting is peak RSS of the whole Python harness where available,
not peak memory of a child process or a particular phase. Root metadata
is still materialized, and large temporary files require disk space.
The dedicated CI targets 1 million notes in Linux and 100,000 in Windows.
These are test targets, not claims of successful execution or proof of
trillion-note support. Real-chart inputs are still required to close
the real-corpus gate. No external list review or engine integration.

The compared layouts in this audit all omit the optional temporal index,
so the measured sizes do not conflate section paging with seek metadata.
