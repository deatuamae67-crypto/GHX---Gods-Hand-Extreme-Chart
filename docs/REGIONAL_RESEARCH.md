# v0.28.1 — trained model corrections and regional feasibility study

The v0.28 initial independent validator reused its file handle variable
while validating model frequencies, causing an AttributeError before
reading the directory. This is corrected without changing the revision
5 grammar. Restore now independently validates the destination archive
and additionally compares its ordered raw-record SHA-256 and exact
serialized chart metadata against the source. Codec 27 chooses each
column representation by the full descriptor plus payload length.

## Regional cost experiment

regional_models.py is a research tool, not a new codec or revision.
It accepts a validated revision 4 archive. It trains one, two, four
or eight banks, each containing five 256-entry frequency tables.
For K banks and B blocks, block ordinal i uses floor(i*K/B).
There is no dependency on decoding other blocks. Only bank counts
not exceeding B are considered, except the single-bank empty case.
Dyadic histograms are accumulated in one pass and combined exactly.
The second pass compares the existing payload to the trained alternative.
Both the reference and independent column inverses must match exact
record bytes before a trained alternative is counted. Ordered record
SHA-256 and source-file SHA-256 are checked.

The counting sink accounts for the complete serialization, using
actual compact block headers, compressed pages, directory entries,
root envelope and footer. With one bank, its byte count must equal
train_models.py's forced revision 5 candidate. With more banks it
counts a **hypothetical** nested root schema using the same envelope
and implicit block-ordinal assignment. There is deliberately no
reader/writer for that hypothetical schema and no file is published.
The output marks these sizes as hypothetical, not supported archives.
This is a finite cost experiment, not statistical clustering or
proof of an optimal partition. If the measured advantage is absent,
do not introduce a new container revision solely to support it.

    python -m unittest discover -s tests -p test_regional.py -v
    python regional_models.py base.ghx
    python regional_benchmark.py --notes 20000
    python regional_benchmark.py --notes 800 --profile absolute --block-target 2048

The benchmark includes a stationary control and a deliberately
nonstationary synthetic distribution. It compares a fast baseline at
20,000 notes and a smaller Absolute baseline at 800 notes. Results
are not real-chart certification. The prior default formats are
unchanged; engine integration and record-list eligibility review
remain deferred.
