# GHX — God's Hand Extreme Chart

An experimental, standalone lossless FNF chart container for God's Hand of Principality and Demise.

**Every note exists. Every note counts once. Every note is preserved.**

GHX v0.1 is a reference implementation, not a record-list-approved format. It preserves one explicit serialized note record per original note, including identical duplicates and ordering. The generic compression layer may exploit byte redundancy; the chart schema contains no note multipliers, count-as-N notes, or procedural generators.

Initial scope: Psych-style JSON charts, bounded block decoding, adaptive lossless codecs, integrity verification and round-trip tests. Native C++ engine integration, very-large-chart ingestion and additional formats are subsequent milestones. No claim is made that GHX always beats THR or achieves a mathematical compression optimum.

See the format specification and reference CLI as they are added. Third-party dependencies and licensing must be reviewed before native integration.
