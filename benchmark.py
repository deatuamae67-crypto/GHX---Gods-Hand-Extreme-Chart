"""Benchmark GHX profiles on a user-supplied Psych JSON chart."""
import argparse
import json
from pathlib import Path
import tempfile
from time import perf_counter

import ghx
import validate_ghx


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("--max-notes", type=int, default=ghx.DEFAULT_LIMIT)
    args = p.parse_args()
    size = args.source.stat().st_size
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        for profile in ("fast", "balanced", "max"):
            out = Path(tmp) / (profile + ".ghx")
            start = perf_counter()
            count = ghx.pack(args.source, out, profile)
            encode_seconds = perf_counter() - start
            start = perf_counter()
            checked = validate_ghx.validate(out, args.max_notes)
            validate_seconds = perf_counter() - start
            if checked["actual_notes"] != count:
                raise RuntimeError("count mismatch")
            ghx.verify(out, args.source, args.max_notes)
            stored = out.stat().st_size
            results.append({
                "profile": profile, "notes": count, "input_bytes": size,
                "ghx_bytes": stored, "ratio": size / stored,
                "bits_per_note_including_metadata": 8 * stored / count if count else None,
                "encode_seconds": encode_seconds, "validate_seconds": validate_seconds,
                "source_equivalent": True
            })
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
