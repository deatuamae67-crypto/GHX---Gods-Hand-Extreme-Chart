"""Measure exact size/packed-page trade-offs without changing the GHE6 wire."""
import hashlib
import json
import random
from time import perf_counter
import adaptive_explicit_pages_research as p
import explicit_id_audit_research as a
import explicit_id_profile_research as e
from test_explicit_id_profile import fixture


def run(n=100000):
    cases = [(f'{k}-{kind}',*fixture(n,k,kind)) for k,kind in ((1,'cycle'),(2,'cycle'),(2,'rare'),(2,'uniform'),(4,'cycle'),(256,'uniform'),(1024,'rare'))]
    # Abruptly varying symbol distributions: independently encoded IDs,
    # not a procedural chart representation in the output format.
    raw,ids,keys=fixture(n,256,'uniform')
    rng=random.Random(921)
    ids=list(range(256))+[rng.randrange(256) if (i//4096)%2 else i%4 for i in range(256,n)]
    raw=b''.join(e.REC.pack(keys[i][0],len(keys[i][1]))+keys[i][1] for i in ids)
    cases.append(('mixed-256',raw,ids,keys))
    for kind,raw,ids,keys in cases:
        start=perf_counter();tag,wire,info=p.choose(raw);elapsed=perf_counter()-start
        v=a.view_for(tag,wire,len(raw),allow_ghe6=True)
        digest=hashlib.sha256(raw).digest();v.verify(digest);rng=random.Random(921)
        ordinals=[0,n-1]+[rng.randrange(n) for _ in range(200)]
        for i in ordinals:
            if v.record_at(i)!=keys[ids[i]]:raise ValueError('query mismatch')
        baseline=next(t for t in info['trials'] if t['stride']==65536)
        bounded=next(t for t in info['trials'] if t['stride']==4096)
        print(json.dumps(dict(fixture=kind,notes=n,record_sha256=digest.hex(),queries=len(ordinals),
              baseline_bytes=baseline['payload_bytes'],small_page_bytes=bounded['payload_bytes'],
              search_seconds=elapsed,**info)),flush=True)

if __name__=='__main__':run()
