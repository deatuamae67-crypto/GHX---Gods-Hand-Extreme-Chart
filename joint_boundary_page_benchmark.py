"""Measure joint boundary/page search on actual GHE6 payloads."""
import argparse
import hashlib
import json
import random
from time import perf_counter, process_time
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

def compare_caps():
    """Compare shared work with independent calls to the same direct writer."""
    from boundary_dp_benchmark import mixed, phase_fixture
    cases = [(name, fixture(name, 20000)) for name in ('identical', 'uniform', 'unique', 'sections')]
    cases.extend([('phase', phase_fixture(20000)), ('shifted', shifted(20000)),
                  ('mixed', mixed()), ('heterogeneous', heterogeneous()),
                  ('alternating_entropy', alternating_entropy()), ('fallback', fixture('uniform', 5003))])
    for name, records in cases:
        caps = (384, 4096, 98304) if name == 'fallback' else (98304, 4096)
        records = list(records)
        summary = dict(fixture=name, notes=len(records), caps=caps, independent_cpu_s=0, shared_cpu_s=0,
                       framed_bytes={cap: 0 for cap in caps})
        for raw, rows in j.v.p.partition(batches(records, 1024), merge=True):
            start = process_time()
            baseline = {cap: j.choose(raw, rows, max_page_bytes=cap) for cap in caps}
            summary['independent_cpu_s'] += process_time()-start
            start = process_time()
            shared, work = j.choose_many(raw, rows, caps)
            summary['shared_cpu_s'] += process_time()-start
            j.v.p.require(shared == baseline, 'different winner, wire or accounting')
            for cap, (_, report) in shared.items():
                summary['framed_bytes'][cap] += report['framed_bytes']
            for key in ('encoded_candidates', 'independent_candidates', 'selected_reencodes',
                        'independent_reencodes'):
                summary[key] = summary.get(key, 0) + work[key]
        print(json.dumps(summary), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--compare-caps', action='store_true')
    if parser.parse_args().compare_caps:
        compare_caps()
    else:
        run()
