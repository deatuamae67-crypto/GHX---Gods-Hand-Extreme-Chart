"""Compare complete GHO2-equivalent and GHO3 metadata bytes."""
import hashlib
import io
import json
import random
import compact_global_ordinal_research as g


def points(counts,stride):
    first=ordinal=0
    for block,n in enumerate(counts):
        end=first+n
        while ordinal<end:
            yield g.ENTRY.pack(block,first)
            ordinal+=stride
        first=end


def measure(counts,stride):
    total=sum(counts);blocks=len(counts);source_size=64+100*blocks
    binding=dict(total=total,blocks=blocks,source_size=source_size,
                 source_hash=hashlib.sha256(b'fixture prefix').digest(),record_hash=hashlib.sha256(b'fixture records').digest())
    raw=list(points(counts,stride));old_pages=[g.encode_page(b''.join(raw[i:i+256]),compact=False) for i in range(0,len(raw),256)]
    baseline=128+8*(len(old_pages)+1)+sum(map(len,old_pages))
    stream=io.BytesIO();report=g.write_index(stream,iter(raw),stride=stride,**binding)
    wire=stream.getvalue();v=g.View(io.BytesIO(wire),len(wire));v.verify(iter(raw),**binding)
    assert report['index_bytes']==len(wire)
    assert report['index_bytes']==sum(report[k] for k in ('header_bytes','directory_bytes','page_bytes','footer_bytes'))
    for i,r in enumerate(raw):assert v.locator(i)==g.ENTRY.unpack(r)
    return dict(notes=total,blocks=blocks,stride=stride,gho2_bytes=baseline,**report)


def run():
    rng=random.Random(921)
    fixtures={'empty':[], 'single-block':[100000], 'equal-blocks':[8192]*128,
              'variable-blocks':[rng.randrange(1,16384) for _ in range(4096)]}
    for name,counts in fixtures.items():
        for stride in (256,1024,4096):
            print(json.dumps(dict(fixture=name,**measure(counts,stride))),flush=True)

if __name__=='__main__':run()
