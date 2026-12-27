"""Compare two native GHX builds on locally available God's Hand mod charts."""
import argparse
import hashlib
import io
import json
import math
from pathlib import Path
import re
from statistics import median
import subprocess
from tempfile import TemporaryDirectory
import time

import ghx
import validate_ghx


def discover(mods, packs, *, large=False):
    """Use only the plain PulseForge folder entries. Skip Drive and local directives."""
    lower, upper = (6_000_000, 24_000_000) if large else (145, 6_000_000)
    names = {line.strip() for line in packs.read_text(encoding="utf-8").splitlines()
             if line.strip() and not line.strip().startswith(("#", "source ", "drive ", "local ", "preserve "))}
    seen = set()
    for folder in sorted(mods.iterdir()):
        if folder.name not in names or not folder.is_dir() or folder.is_symlink():
            continue
        for path in sorted(folder.rglob("*"), key=lambda p: p.as_posix()):
            if path.suffix.lower() != ".json" or path.name.lower() == "events.json":
                continue
            if not {"data", "charts"}.intersection(p.lower() for p in path.relative_to(folder).parts[:-1]):
                continue
            if path.is_symlink() or not path.is_file() or not lower < path.stat().st_size <= upper:
                continue
            data = path.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            if digest not in seen:
                seen.add(digest)
                yield path.relative_to(mods), digest, data


def describe(data):
    count = 0
    first = None

    def visit(section, note):
        nonlocal count, first
        if not count:
            if not -(2**31) <= note[0] < 2**31:
                raise ValueError("first window outside native benchmark range")
            first = math.floor(note[0])
        count += 1

    ghx.parse_chart(io.StringIO(data.decode("utf-8")), visit)
    if not count:
        raise ValueError("no notes")
    return count, first


def run(program, *args):
    return subprocess.run([program, *args], check=True, stdout=subprocess.PIPE).stdout


def compare(source, root, builds, count, first, rounds, reverse, ordinals):
    paths = {name: root / (name + ".ghx") for name in builds}
    samples = {name: [] for name in builds}
    for i in range(rounds):
        order = reversed(builds) if (i + reverse) % 2 else builds
        for name in order:
            build, target = builds[name], paths[name]
            target.unlink(missing_ok=True)
            start = time.perf_counter_ns()
            run(build / "ghx-native", "pack", source, target)
            pack_us = (time.perf_counter_ns() - start) / 1000
            stats = json.loads(run(build / "window-benchmark", target, str(first)))
            if stats["notes"] != count or not stats["first_matches"]:
                raise ValueError(f"{name} returned a bad note count or empty first window")
            stats.update(pack_us=pack_us, bytes=target.stat().st_size)
            if samples[name] and stats["bytes"] != samples[name][0]["bytes"]:
                raise ValueError(f"{name} produced inconsistent archive sizes")
            if ordinals:
                lookup = json.loads(run(build / "ordinal-benchmark", target))
                stats["ordinal_ns"] = lookup["median_batch_ns_per_note"]
            samples[name].append(stats)

    # Count every occurrence in both readers. Compare the candidate against the
    # source independently of the baseline and require backwards readability.
    previous, current = paths["baseline"], paths["candidate"]
    if ghx.verify(current, source) != count or validate_ghx.validate(current)["actual_notes"] != count:
        raise ValueError("reference validation count mismatch")
    old, new = builds["baseline"] / "ghx-native", builds["candidate"] / "ghx-native"
    ordered = run(old, "records", previous)
    if run(old, "records", current) != ordered or run(new, "records", current) != ordered:
        raise ValueError("decoded record bytes differ")
    for key in ("first_matches", "matches"):
        if len({s[key] for group in samples.values() for s in group}) != 1:
            raise ValueError(f"inconsistent {key}")
    return {name: {key: median(s[key] for s in group) for key in group[0]}
            for name, group in samples.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mods", type=Path, required=True, help="PulseForge mods directory")
    parser.add_argument("--packs", type=Path, required=True, help="God's Hand modpacks/packs.txt")
    parser.add_argument("--baseline", type=Path, required=True, help="directory with native tools")
    parser.add_argument("--candidate", type=Path, required=True, help="directory with native tools")
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--large", action="store_true",
                        help="select only sources from 6,000,001 through 24,000,000 bytes")
    parser.add_argument("--ordinals", action="store_true", help="also run ordinal-benchmark")
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("--rounds must be positive")
    builds = {"baseline": args.baseline.resolve(), "candidate": args.candidate.resolve()}
    results, excluded = [], []
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        for path, digest, data in discover(args.mods, args.packs, large=args.large):
            try:
                count, first = describe(data)
            except ValueError as exc:
                excluded.append({"path": path.as_posix(), "reason": str(exc)})
                continue
            source = root / "input.json"
            source.write_bytes(data)
            suffix = re.search(r"-(easy|normal|hard|insane|infernal)(?:-\d+)?$", path.stem.lower())
            stats = compare(source, root, builds, count, first, args.rounds, len(results), args.ordinals)
            results.append(dict(path=path.as_posix(), sha256=digest, mod=path.parts[0],
                                difficulty=suffix[1] if suffix else "unmarked", source_bytes=len(data),
                                notes=count, first_ms=first, **stats))
    if not results:
        parser.error("no usable charts found")
    totals = {name: {k: sum(row[name][k] for row in results)
                     for k in ("bytes", "pack_us", "record_scan_us", "open_to_first_us", "warm_query_us")}
              for name in builds}
    for name in builds:
        if all("verified_open_us" in row[name] for row in results):
            totals[name]["verified_open_us"] = sum(row[name]["verified_open_us"] for row in results)
        if args.ordinals:
            totals[name]["median_ordinal_ns"] = median(row[name]["ordinal_ns"] for row in results)
    fingerprint = hashlib.sha256("".join(sorted(row["sha256"] for row in results)).encode()).hexdigest()
    print(json.dumps(dict(rounds=args.rounds, charts=len(results), corpus_sha256=fingerprint,
                          notes=sum(row["notes"] for row in results), excluded=excluded,
                          totals=totals, results=results), indent=2))


if __name__ == "__main__":
    main()
