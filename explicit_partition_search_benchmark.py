"""Actual GHE6 payload sizes and revision-4 block framing across partitions.

Includes dictionary, page directory and compressed IDs, plus the exact
physical block header length. Excludes global directory, chart metadata,
index and trailer. This is not a complete GHXO size measurement.
"""
import hashlib
import json
import random
from time import perf_counter
import compact_explicit_header_research as h
import explicit_block_partition as p
from explicit_block_partition_benchmark import fixture, batches, var_size
from explicit_partition_search import GRID, policies, winner


def measure(records, span=1024, search=GRID):
    search = policies(search)
    expected = hashlib.sha256(b''.join(records)).digest()
    results = []
    for policy in search:
        start = perf_counter(); sha = hashlib.sha256()
        rows = blocks = payload = header = packed = 0
        for raw, count in p.partition(batches(records, span), target=policy.target,
                                      key_limit=policy.keys, merge=policy.merge):
            candidates = h.candidates(raw, (65536,))
            p.require(len(candidates) == 1, 'GHE6 candidate missing')
            wire, meta = candidates[0]
            p.require(meta['explicit_ids'] == count and meta['logical_id_bits'] >= count, 'occurrence count')
            decoded = h.decode(wire, len(raw))
            p.require(decoded == raw, 'record inverse mismatch')
            sha.update(decoded); rows += count; blocks += 1
            payload += len(wire); packed += meta['packed_id_bytes']
            header += 33 + var_size(count) + var_size(len(raw))
        p.require(rows == len(records) and sha.digest() == expected, 'source identity')
        results.append(dict(policy=policy.settings(), blocks=blocks, notes=rows,
                            payload_bytes=payload, header_bytes=header, framed_bytes=payload+header,
                            packed_id_bytes=packed, record_sha256=sha.hexdigest(), seconds=perf_counter()-start))
    best = winner([r['framed_bytes'] for r in results])
    return dict(trials=results, selected=best, saved_bytes=results[0]['framed_bytes']-results[best]['framed_bytes'])


def phase_fixture(n):
    rng = random.Random(921)
    for i in range(n):
        note = b'[%d,1,0]' % rng.randrange(128)
        yield p.REC.pack(i // 2500, len(note)) + note


def run(n=20000):
    for kind in ('identical', 'uniform', 'unique', 'sections', 'phase'):
        records = list(phase_fixture(n) if kind == 'phase' else fixture(kind, n))
        print(json.dumps(dict(fixture=kind, source_rows=1024, **measure(records))), flush=True)


if __name__ == '__main__':
    run()
