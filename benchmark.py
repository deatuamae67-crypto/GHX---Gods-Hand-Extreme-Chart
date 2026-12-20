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
    p.add_argument("--profiles", nargs="+", choices=ghx.PROFILES,
                   default=["auto"])
    p.add_argument("--block-size", type=int, default=ghx.AUTO_BLOCK)
    args = p.parse_args()
    size = args.source.stat().st_size
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        for profile in args.profiles:
            out = Path(tmp) / (profile + ".ghx")
            start = perf_counter()
            count = ghx.pack(args.source, out, profile, args.block_size, indexed=True,
                             compressed_manifest=True, max_notes=args.max_notes)
            encode_seconds = perf_counter() - start
            start = perf_counter()
            decoded = ghx.verify(out, limit=args.max_notes)
            read_seconds = perf_counter() - start
            start = perf_counter()
            checked = validate_ghx.validate(out, args.max_notes)
            validate_seconds = perf_counter() - start
            if checked["actual_notes"] != count or decoded != count:
                raise RuntimeError("count mismatch")
            ghx.verify(out, args.source, args.max_notes)
            stored = out.stat().st_size
            codecs = {}
            with ghx.Reader(out) as reader:
                for offset in reader.offsets:
                    reader.file.seek(offset + 4)
                    codec = reader.file.read(1)[0]
                    codecs[codec] = codecs.get(codec, 0) + 1
            results.append({
                "profile": profile, "notes": count, "input_bytes": size,
                "ghx_bytes": stored, "ratio": size / stored,
                "bits_per_note_including_metadata": 8 * stored / count if count else None,
                "block_size": args.block_size, "indexed": True,
                "encode_seconds": encode_seconds, "read_seconds": read_seconds,
                "read_notes_per_second": count / read_seconds if read_seconds else None,
                "validate_seconds": validate_seconds,
                "codec_blocks": codecs,
                "source_equivalent": True
            })
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
