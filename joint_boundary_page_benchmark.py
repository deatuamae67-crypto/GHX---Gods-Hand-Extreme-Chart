"""Measure joint boundary/page search on actual GHE6 payloads."""
import hashlib
import json
import random
from time import perf_counter
import joint_boundary_page_research as j
from explicit_block_partition_benchmark import fixture,batches
from vocabulary_boundary_benchmark import shifted
from boundary_dp_benchmark import heterogeneous


def alternating_entropy(n=65536):
    rng=random.Random(921)
    for i in range(n):
        k=rng.randrange(256) if (i//4096)%2 else i%256
        note=b'[%d,1,0]'%k
        yield j.v.p.REC.pack(0,len(note))+note


def measure(records,cap=j.MAX_PAGE_BYTES):
    start=perf_counter(); sha=hashlib.sha256();reports=[];count=0
    for raw,rows in j.v.p.partition(batches(records,1024),merge=True):
        blocks,report=j.choose(raw,rows,max_page_bytes=cap);reports.append(report)
        for b in blocks:sha.update(b.raw);count+=b.rows
    assert count==len(records) and sha.digest()==hashlib.sha256(b''.join(records)).digest()
    return dict(notes=count,page_cap=cap,fixed_bytes=sum(r['fixed_bytes'] for r in reports),
        joint_bytes=sum(r['framed_bytes'] for r in reports),fixed_peak=max(r['fixed_max_page_bytes'] for r in reports),
        joint_peak=max(r['max_page_bytes'] for r in reports),edges=sum(r['evaluated_edges'] for r in reports),
        candidates=sum(r['encoded_candidates'] for r in reports),reencodes=sum(r['selected_reencodes'] for r in reports),
        parents=reports,seconds=perf_counter()-start)


def run():
    for name,records in (('identical',list(fixture('identical',20000))),('uniform',list(fixture('uniform',20000))),
                         ('shifted',list(shifted(20000))),('heterogeneous',list(heterogeneous())),
                         ('alternating_entropy',list(alternating_entropy()))):
        for cap in (j.MAX_PAGE_BYTES,4096):
            print(json.dumps(dict(fixture=name,**measure(records,cap))),flush=True)

if __name__=='__main__':run()
