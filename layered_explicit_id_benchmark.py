"""Compare complete GHE1 and GHE2 payloads on identical explicit ID pages."""
import hashlib
import json
import random
from time import perf_counter
import explicit_id_profile_research as e
import layered_explicit_id_research as g
from test_explicit_id_profile import fixture


def run(n=100000):
    for k, kind in ((1,'cycle'),(2,'cycle'),(2,'rare'),(2,'uniform'),
                    (4,'cycle'),(256,'uniform'),(1024,'rare')):
        raw, ids, keys = fixture(n,k,kind); digest=hashlib.sha256(raw).digest()
        old={m['stride']:len(w) for w,m in e.candidates(raw)}
        for wire, meta in g.candidates(raw):
            v=g.View(wire,len(raw));v.verify(digest);rng=random.Random(921)
            ordinals=[0,n-1]+[rng.randrange(n) for _ in range(200)]
            start=perf_counter()
            for i in ordinals:
                if v.record_at(i)!=keys[ids[i]]:
                    raise ValueError('query mismatch')
            previous=old.get(v.stride)
            if previous is not None and len(wire)>previous:
                raise ValueError('same-stride regression')
            print(json.dumps(dict(k=k,kind=kind,notes=n,record_sha256=digest.hex(),
                previous_bytes=previous,bits_per_note=8*len(wire)/n,
                queries=len(ordinals),query_seconds=perf_counter()-start,**meta)),flush=True)


if __name__=='__main__':
    run()
