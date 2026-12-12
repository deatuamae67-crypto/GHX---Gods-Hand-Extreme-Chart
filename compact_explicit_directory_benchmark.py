"""Compare GHE4 packed directory to the exact same GHE3 components."""
import hashlib
import json
import random
import compact_explicit_directory_research as c
from test_explicit_id_profile import fixture


def run(n=100000):
    for k,kind in ((1,'cycle'),(2,'cycle'),(2,'rare'),(2,'uniform'),(4,'cycle'),(256,'uniform'),(1024,'rare')):
        raw,ids,keys=fixture(n,k,kind); digest=hashlib.sha256(raw).digest()
        for wire,info in c.candidates(raw,(256,4096,65536)):
            v=c.View(wire,len(raw));v.verify(digest);rng=random.Random(921)
            ordinals=[0,n-1]+[rng.randrange(n) for _ in range(200)]
            for i in ordinals:
                if v.record_at(i)!=keys[ids[i]]:raise ValueError('query mismatch')
            print(json.dumps(dict(k=k,kind=kind,notes=n,bits_per_note=8*len(wire)/n,
                queries=len(ordinals),record_sha256=digest.hex(),**info)),flush=True)


if __name__=='__main__':run()
