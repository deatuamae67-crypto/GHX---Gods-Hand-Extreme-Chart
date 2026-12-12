"""Compare GHE2 and GHE3 on identical explicit-ID fixtures."""
import hashlib
import json
import random
import layered_explicit_id_research as g
import extended_explicit_id_research as x
from test_explicit_id_profile import fixture


def run(n=100000):
    for k,kind in ((1,'cycle'),(2,'cycle'),(2,'rare'),(2,'uniform'),(4,'cycle'),(256,'uniform'),(1024,'rare')):
        raw,ids,keys=fixture(n,k,kind);digest=hashlib.sha256(raw).digest()
        prior={m['stride']:len(w) for w,m in g.candidates(raw,(4096,65536))}
        for wire,info in x.candidates(raw,(4096,65536)):
            v=x.View(wire,len(raw));v.verify(digest);rng=random.Random(921)
            ordinals=[0,n-1]+[rng.randrange(n) for _ in range(200)]
            for i in ordinals:
                if v.record_at(i)!=keys[ids[i]]:raise ValueError('query mismatch')
            if len(wire)>prior[v.stride]:raise ValueError('same-stride regression')
            print(json.dumps(dict(k=k,kind=kind,notes=n,prior_bytes=prior[v.stride],bits_per_note=8*len(wire)/n,queries=len(ordinals),record_sha256=digest.hex(),**info)),flush=True)


if __name__=='__main__':run()
