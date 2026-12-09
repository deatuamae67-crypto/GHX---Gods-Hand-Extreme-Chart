"""Small, reproducible synthetic benchmarks (not record-list charts)."""
import argparse
import json
from pathlib import Path
import random
import tempfile
from time import perf_counter

import ghx
import validate_ghx


def fixture(path, kind, n):
    rng = random.Random(2026)
    with path.open("w", encoding="utf-8") as f:
        f.write('{"song":{"song":"synthetic benchmark only","notes":[')
        for start in range(0, n, 2048):
            if start:
                f.write(",")
            f.write('{"sectionNotes":[')
            for i in range(start, min(n, start+2048)):
                if i != start:
                    f.write(",")
                if kind == "regular":
                    note = [125*i, i % 8, 0]
                elif kind == "dense":
                    note = [i//32, i % 8, 0, "Normal"]
                elif kind == "typed":
                    note = [i*3+rng.randrange(3), rng.randrange(8),
                            rng.choice([0,125,250]), rng.choice(["Custom alpha", "Custom beta", "Normal"]),
                            {"animation":rng.choice(["alt-left", "alt-right", "standard"])}]
                elif kind == "contextual":
                    # No note generator is stored in the archive: explicit input rows.
                    pattern = (0, 3, 1, 2, 0, 7, 5, 6)
                    lane = pattern[(i + (i//61)%4) % len(pattern)]
                    note = [i*4 + rng.choice([0,0,0,1]), lane,
                            rng.choice([0,0,125]), rng.choice(["Normal","Alt"])]
                else:
                    note = [i*3 + rng.random()*2, rng.randrange(8),
                            rng.choice([0, 0, 0, 125, 250]), rng.choice(["", "Alt", "Custom"])]
                f.write(json.dumps(note, separators=(",", ":")))
            f.write("]}")
        f.write("]}}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--notes", type=int, default=20000)
    args = parser.parse_args()
    if not 1 <= args.notes <= 100000:
        parser.error("synthetic fixture size must be 1..100000")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        for kind in ("regular", "dense", "irregular", "typed", "contextual"):
            src = base / (kind+".json")
            fixture(src, kind, args.notes)
            for profile in ("legacy-max", "v02-absolute", "v03-absolute", "v04-absolute", "v11-absolute", "v12-absolute", "v13-absolute", "v14-absolute", "absolute"):
                dest = base / (kind+"-"+profile+".ghx")
                start = perf_counter()
                count = ghx.pack(src, dest, profile)
                elapsed = perf_counter()-start
                if count != args.notes or validate_ghx.validate(dest)["actual_notes"] != count:
                    raise RuntimeError("count mismatch")
                ghx.verify(dest, src)
                print(json.dumps({"fixture": kind, "profile": profile, "notes": count,
                                  "json_bytes": src.stat().st_size,
                                  "ghx_bytes": dest.stat().st_size,
                                  "pack_seconds": round(elapsed, 6),
                                  "verified": True}), flush=True)


if __name__ == "__main__":
    main()
