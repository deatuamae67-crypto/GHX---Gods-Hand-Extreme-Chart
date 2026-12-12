"""Physical GHO3 index comparison with existing tuned search and libdeflate."""
import hashlib
import io
import json
from time import perf_counter
import compact_global_ordinal_research as g
from compact_global_ordinal_benchmark import points
from tuned_global_ordinal_benchmark import cases


def measure(counts,stride):
    binding=dict(total=sum(counts),blocks=len(counts),source_size=64+100*len(counts),
                 source_hash=hashlib.sha256(b'fixture prefix').digest(),record_hash=hashlib.sha256(b'fixture records').digest())
    items=list(points(counts,stride));results=[]
    for search in ('tuned','libdeflate'):
        out=io.BytesIO();start=perf_counter()
        report=g.write_index(out,iter(items),stride=stride,compression_search=search,**binding)
        seconds=perf_counter()-start;wire=out.getvalue();v=g.View(io.BytesIO(wire),len(wire))
        v.verify(iter(items),**binding)
        for i,item in enumerate(items):assert v.locator(i)==g.ENTRY.unpack(item)
        assert len(wire)==report['index_bytes'];results.append((wire,report,seconds))
    old,new=results
    assert len(new[0])<=len(old[0])
    if len(new[0])==len(old[0]):assert new[0]==old[0]
    return dict(notes=sum(counts),blocks=len(counts),stride=stride,locators=len(items),tuned_bytes=len(old[0]),alternate_bytes=len(new[0]),tuned_seconds=old[2],alternate_seconds=new[2])


def run():
    for name,counts in cases():
        for stride in g.STRIDES:print(json.dumps(dict(fixture=name,**measure(counts,stride))),flush=True)

if __name__=='__main__':run()
