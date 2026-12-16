# Checking individual notes for the FNF Note World Record List

This is an offline implementation of the mechanical parts of the supplied rulebook v1.0. The output is evidence for review. Only the list staff can decide eligibility. The project maintainer reports that GHX has been accepted by the list. This does not automatically approve any particular chart or submission; the verifier still leaves the per-submission staff decision pending, and this repository does not establish a universal comparison with IUTK.

## Start with the original chart

Keep a copy of the individually authored Psych JSON, all external event files, scripts and a recording. The commands below run from the GHX checkout after installing the [strict storage dependencies](STRICT_STORAGE.md). Use a new destination. Set the note budget to the expected upper bound, including on audit. Its default is 10 million.

```sh
python wr_list.py song.json --max-notes 100000001
python strict_storage_research.py build song.json song.ghxs \
    --wr-list --maximum --align-rows 65536 --max-notes 100000001
python audit_explicit_ordinal.py song.ghxs --source-chart song.json \
    --source-note-bytes --wr-list --max-notes 100000001 > data-proof.json
```

The example budget permits a chart one note above the rule 3.1 threshold. It never sets the result. The audit derives the actual total. To bind a trusted digest of the ordered records, use `build --expected-sha256 HEX` and `audit_explicit_ordinal.py --expected-record-sha256 HEX`. For an existing paged GHX input, add `--source-chart song.json` to the WR build. Each stored note array must retain the original UTF-8 bytes for that build path. For a legacy archive made from canonicalized arrays, the standalone audit can compare canonical note values if `--source-note-bytes` is omitted.

A plain JSON submission can be checked directly with `python wr_list.py song.json --submission submission.json`. The two Python commands look for `events.json` beside the inputs, case-insensitively. Add `--events-json PATH` on review for a sidecar in another directory. Check again in the final game directory if the files move or change.

## Inspect a custom file without the game

Use a fresh destination to recover a Psych JSON that other tools can read. The separate output limit is in bytes. Admission still enforces the note limit.

```sh
python audit_explicit_ordinal.py song.ghxs --export-json inspect.json \
    --max-notes 100000001 --max-export-bytes 4294967296 > inspection-proof.json
```

The exporter reads each ID in order and writes one array per occurrence. It reparses the entire temporary output against the archive before installation, comparing every array byte and section, as well as chart metadata. `json_export` contains the output SHA-256, byte count, record digest and number of checked arrays. Metadata formatting and the final newline can differ from the source. The default output limit is 512 MiB. A tiny compressed file can expand to gigabytes. Allocate space for the restored archive and the JSON. An export is a derived copy. Keep the independent original for `--source-chart`. You can combine this option with the original-source and submission checks in one command.

## Share the offline verifier

To give reviewers the corresponding source without a checkout or game build, make a reproducible Python zip application. The archive contains the local reader modules, format documentation, blank submission form and an internal SHA-256 manifest. It excludes charts, recordings and platform libraries. Compare its entire file digest with the builder output from a trusted checkout. Inspect the sources with any ZIP reader before running them.

```sh
python tools/package_verifier.py ghx-audit.pyz
python ghx-audit.pyz json song.json
python ghx-audit.pyz build song.json song.ghxs --wr-list --fast
python ghx-audit.pyz audit song.ghxs --source-chart song.json --source-note-bytes \
    --wr-list --export-json inspect.json
```

Use Python 3.10 or later with `zstandard==0.25.0` and the shared Zstandard and Brotli libraries. On Windows, set `GHX_CODEC_LIBRARY_DIR` to the directory containing the codec DLLs. All commands accept `--max-notes` and `--help`. The `json` and `audit` commands expose the same checks as `wr_list.py` and `audit_explicit_ordinal.py`. The optional `build`, `pack`, `optimize` and `unpack` commands run the corresponding strict storage operations. Skip the build command when reviewing an existing submission. To prioritize size over encoder time, use `--maximum` in place of `--fast` and a new destination. The reference CI also publishes a commit-specific `ghx-audit.pyz` artifact with a build report after its Ubuntu/Python 3.12 checks succeed. The archive contains source code. Its checksums alone cannot establish that its author is trustworthy.

## What is checked

| Rule | Evidence and limits |
| --- | --- |
| 1, 2.1, 6 | At least one note. Each JSON array represents one head. Every GHXO occurrence uses a separate packed ID of 1–12 bits. Each ID selects one complete key, even for equal notes on the same lane. A missing, extra or reordered record fails comparison with the source. |
| 2.1, 2.2 | Known CS, NM, repeat and pattern directives, combo edits and writes to score counters are refused. InitState is allowed. Inspect third-party scripts, event aliases and any other generated data manually. |
| 3.1, 7 | Every submission needs a download link. The report separately flags totals strictly greater than 100,000,000. The file hash must match a downloaded copy. |
| 3.2, 7 | A recording URL and a positive declaration of continuous counter visibility are required for submission checks. Review the full video, including transitions and pauses. |
| 3.3, 4, 5 | The rulebook lists JSON, BIN, THR and KREMK. The tools here cover Psych JSON and the documented custom strict GHXO/GHXS profile. BIN.ZST and IUTK, including renamed FNC1 input, are refused. A generic BIN extension alone does not establish a format. |
| 8 | The report keeps `staff_decision` pending. Passing a data check never establishes a world record. |

The archive reader walks every ID, checks bit widths, first use, padding, extents and block hashes. A separate sequential bit reader compares each section and note with the original JSON and verifies the parsed metadata. The ordered digest is SHA-256 over `uint32_le(section) || uint32_le(byte_length) || note_bytes` for every occurrence in order. The report also includes the SHA-256 of the entire custom file and the original source. See [the transport specification](STRICT_STORAGE.md) for reproduction and resource limits.

The supported note array has time, nonnegative integer lane, nonnegative sustain and an optional string, Boolean or null type. Store events in the events array. The verifier rejects unsupported note payloads, including negative-lane legacy events in the note stream. A nonchronological source can still be audited, but the fork needs chronological data for paged gameplay.

Generic byte compression is reversible. It never grants extra hits. No note count, loop, generator, dictionary entry or time formula supplies additional notes. A compressed file can be smaller than one bit per note when **the explicit IDs** are highly compressible. This says nothing about authorship. An already expanded JSON file cannot prove that a person authored it individually. Retain the source history and disclose how the chart was made. Synthetic benchmark fixtures are for engineering tests only.

## Check the submission fields

Copy [the blank form](wr-submission.example.json), fill in every required field and set `counter_visible_throughout` to true only after watching the recording. The total must be the exact integer in the proof. Optionally add `chart_sha256` with the lowercase hash of the exact file offered for download. Run the following command on the final custom file.

```sh
python audit_explicit_ordinal.py song.ghxs --source-chart song.json \
    --source-note-bytes --submission submission.json \
    --max-notes 100000001 > submission-check.json
```

To compare a separate local copy obtained from the download link, add `--downloaded-chart path/to/copy.ghxs` to the final audit. For JSON, add `--downloaded-chart path/to/copy.json` to `wr_list.py`. The file must have exactly the same SHA-256, including metadata and whitespace. The report adds `downloaded_copy_matches` when the check succeeds. A hard link or symbolic link back to the original does not provide a separate copy.

The checker validates field presence, integer equality and HTTP(S) URL syntax offline. It does not retrieve the links, verify ownership or determine video content. Compare the download with the local hash and check that viewers can read the counter throughout. Include the recording, chart link, engine build details, proof and format documentation for staff. No command here sends a submission.
