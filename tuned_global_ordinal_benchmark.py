"""Measure complete GHO3 index sizes using existing zlib page modes."""
import hashlib
import io
import json
import random
from time import perf_counter
import compact_global_ordinal_research as g
from compact_global_ordinal_benchmark import points


def cases():
    rng=random.Random(921)
    return (('empty',[]),('single',[100000]),('equal',[8192]*128),
            ('variable',[rng.randrange(1,16384) for _ in range(4096)]),
            ('clustered',[1 if i%7 else 16384 for i in range(4096)]))


def measure(counts,stride):
    binding=dict(total=sum(counts),blocks=len(counts),source_size=64+100*len(counts),
                 source_hash=hashlib.sha256(b'fixture prefix').digest(),record_hash=hashlib.sha256(b'fixture records').digest())
    items=list(points(counts,stride));results=[]
    for search in ('standard','tuned'):
        out=io.BytesIO();start=perf_counter()
        report=g.write_index(out,iter(items),stride=stride,compression_search=search,**binding)
        elapsed=perf_counter()-start;wire=out.getvalue();v=g.View(io.BytesIO(wire),len(wire))
        v.verify(iter(items),**binding)
        for i,item in enumerate(items):assert v.locator(i)==g.ENTRY.unpack(item)
        assert len(wire)==report['index_bytes']
        results.append((wire,report,elapsed))
    old,new=results
    assert len(new[0])<=len(old[0])
    if len(new[0])==len(old[0]):assert new[0]==old[0]
    return dict(notes=sum(counts),blocks=len(counts),stride=stride,locators=len(items),
                standard_bytes=len(old[0]),tuned_bytes=len(new[0]),standard_seconds=old[2],tuned_seconds=new[2],
                standard_pages=old[1]['page_bytes'],tuned_pages=new[1]['page_bytes'],
                standard_directory=old[1]['directory_bytes'],tuned_directory=new[1]['directory_bytes'])


def run():
    for name,counts in cases():
        for stride in g.STRIDES:print(json.dumps(dict(fixture=name,**measure(counts,stride))),flush=True)


if __name__=='__main__':run()
