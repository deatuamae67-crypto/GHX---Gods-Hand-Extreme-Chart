"""Measure admission, snapshot construction and random ordinal access separately."""
import argparse
from array import array
import hashlib
import json
from pathlib import Path
import random
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import audit_explicit_ordinal as audit
import explicit_ordinal_research as explicit
import ghx
import strict_storage_research as storage


def benchmark(path, *, max_notes, max_bytes, queries, seed=7463, expected=None, check_all=False):
    if not 1 <= queries <= 10_000_000:
        raise ValueError('query budget')
    path = Path(path)
    name = path.name.lower()
    start = time.process_time()
    if name.endswith(('.ghxs', '.ghxo.zst')):
        source = storage.open_view(path, max_notes, ghxs=name.endswith('.ghxs'))
    else:
        source = explicit.View(path, max_notes)
    with source as view:
        info = view.audit(expected)
        admitted = time.process_time()
        if not view.total:
            raise ValueError('random access requires at least one note')
        direct = view.snapshot(max_bytes)
        ready = time.process_time()
        result = dict(admission_cpu_seconds=admitted-start, snapshot_cpu_seconds=ready-admitted,
                      notes=view.total, blocks=view.blocks, uniform_rows=direct.uniform_rows,
                      snapshot_bytes=direct.storage_bytes, record_sha256=direct.record_sha256,
                      explicit_ids=info['explicit_ids'], logical_id_bits=info['logical_id_bits'],
                      trusted_digest_matched=info['trusted_digest_matched'])
        if check_all:
            # Independent sequential bit reader, sharing no ordinal lookup
            # code. Check every slot and the final packed/record digests.
            scan = audit._scan(view, max_notes)
            for i, record in enumerate(scan):
                if direct.at(i) != record:
                    raise ValueError('lookup mismatch at ordinal '+str(i))
            proof = scan.finish()
            view._stable()
            if proof['explicit_occurrences'] != view.total or proof['record_sha256'] != direct.record_sha256:
                raise ValueError('snapshot occurrence digest')
            result.update(full_check=proof, check_cpu_seconds=time.process_time()-ready)
        rng = random.Random(seed)
        points = array('Q', (rng.randrange(view.total) for _ in range(queries)))
        reference = hashlib.sha256()
        for ordinal in (0, view.total-1, *points[:min(64, queries)]):
            section, note = view.record_at(ordinal)
            reference.update(ghx.RECORD.pack(section, len(note)))
            reference.update(note)
    # The source descriptors and any temporary uncompressed archive have
    # already been closed. Time just the zero-copy lookup, without hashing.
    at = direct.at
    begin = time.process_time_ns()
    for ordinal in points:
        at(ordinal)
    ns = time.process_time_ns()-begin
    sample = hashlib.sha256()
    for ordinal in (0, direct.total-1, *points[:min(64, queries)]):
        section, note = at(ordinal)
        sample.update(ghx.RECORD.pack(section, len(note)))
        sample.update(note)
    if reference.digest() != sample.digest():
        raise ValueError('snapshot random access digest')
    result.update(seed=seed, queries=queries, query_cpu_ns=ns, ns_per_lookup=ns/queries,
                  disk_comparisons=2+min(64, queries), sample_sha256=sample.hexdigest())
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--max-notes', type=int, default=ghx.DEFAULT_LIMIT)
    parser.add_argument('--max-bytes', type=int, default=256 << 20, help='retained binary table budget')
    parser.add_argument('--queries', type=int, default=100_000)
    parser.add_argument('--seed', type=int, default=7463)
    parser.add_argument('--expected-record-sha256')
    parser.add_argument('--check-all', action='store_true', help='compare every lookup with a sequential ID scan')
    args = parser.parse_args()
    print(json.dumps(benchmark(args.archive, max_notes=args.max_notes, max_bytes=args.max_bytes,
                               queries=args.queries, seed=args.seed, expected=args.expected_record_sha256,
                               check_all=args.check_all), indent=2, sort_keys=True))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, OverflowError) as exc:
        raise SystemExit(str(exc)) from exc
