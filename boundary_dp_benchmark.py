"""Compare exact local boundary baseline and bounded DAG search."""
import hashlib
import json
import random
from time import perf_counter
import boundary_dp_research as dp
import explicit_block_partition as p
from explicit_block_partition_benchmark import fixture,batches
from explicit_partition_search_benchmark import phase_fixture
from vocabulary_boundary_benchmark import shifted


def mixed():
    rng=random.Random(921)
    # Small and large phase alphabets with unequal lengths, same section.
    for count,k,base in ((3000,8,0),(2000,8,8),(5000,64,16),(5000,64,80),(5000,4,144)):
        for _ in range(count):
            note=b'[%d,1,0]'%(base+rng.randrange(k))
            yield p.REC.pack(0,len(note))+note


def heterogeneous():
    rng=random.Random(921)
    for section,k in enumerate((1,1,128,128,1,1,1,128)):
        for _ in range(2500):
            note=b'[%d,1,0]'%rng.randrange(k)
            yield p.REC.pack(section,len(note))+note


def measure(records):
    start=perf_counter(); sha=hashlib.sha256(); reports=[]; count=0
    for raw,rows in p.partition(batches(records,1024),merge=True):
        blocks,report=dp.choose(raw,rows);reports.append(report)
        for b in blocks:sha.update(b.raw);count+=b.rows
    assert count==len(records) and sha.digest()==hashlib.sha256(b''.join(records)).digest()
    return dict(notes=count,baseline_bytes=sum(r['baseline_bytes'] for r in reports),
                dp_bytes=sum(r['framed_bytes'] for r in reports),edges=sum(r['evaluated_edges'] for r in reports),
                reencodes=sum(r['selected_reencodes'] for r in reports),parents=reports,seconds=perf_counter()-start)


def run():
    for name in ('identical','uniform','unique','sections','phase','shifted','mixed','heterogeneous'):
        records=list(heterogeneous() if name=='heterogeneous' else mixed() if name=='mixed' else shifted(20000) if name=='shifted' else phase_fixture(20000) if name=='phase' else fixture(name,20000))
        print(json.dumps(dict(fixture=name,**measure(records))),flush=True)

if __name__=='__main__':run()
