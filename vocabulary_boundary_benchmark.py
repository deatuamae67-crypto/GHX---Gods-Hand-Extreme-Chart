"""Compare local boundary proposals against the eight existing policies."""
import hashlib
import json
import random
from time import perf_counter
import explicit_block_partition as p
from explicit_block_partition_benchmark import fixture, batches
from explicit_partition_search_benchmark import measure, phase_fixture
import vocabulary_boundary_research as v


def shifted(n):
    rng = random.Random(921)
    for i in range(n):
        # Distinct temporal vocabularies without a section change.
        note = b'[%d,1,0]' % ((i//max(1,n//2))*64+rng.randrange(64))
        yield p.REC.pack(0,len(note))+note


def local(records, span=1024):
    start = perf_counter(); sha = hashlib.sha256()
    blocks = rows = size = payload = ranges = 0; selected = {}; parents = []
    for raw,count in p.partition(batches(records,span), merge=True):
        parts, report = v.choose(raw,count)
        parents.append(report)
        selected[report['policy']] = selected.get(report['policy'],0)+1
        ranges += report['encoded_ranges']
        for block in parts:
            sha.update(block.raw); rows += block.rows; blocks += 1
            size += block.framed_bytes; payload += len(block.wire)
    assert rows == len(records) and sha.digest() == hashlib.sha256(b''.join(records)).digest()
    return dict(notes=rows, blocks=blocks, framed_bytes=size, payload_bytes=payload, encoded_ranges=ranges,
                selected=selected, parents=parents, seconds=perf_counter()-start)


def run(n=20000):
    for kind in ('identical','uniform','unique','sections','phase','shifted'):
        records = list(phase_fixture(n) if kind=='phase' else shifted(n) if kind=='shifted' else fixture(kind,n))
        baseline=measure(records)
        best=baseline['trials'][baseline['selected']]['framed_bytes']
        report=local(records)
        print(json.dumps(dict(fixture=kind,grid_bytes=best,grid_policy=baseline['selected'],**report,
                              best_bytes=min(best,report['framed_bytes']))),flush=True)

if __name__=='__main__':run()
