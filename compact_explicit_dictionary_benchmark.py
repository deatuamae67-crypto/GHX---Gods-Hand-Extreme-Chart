"""Paired GHE4/GHE5 dictionary-only comparison on explicit ID pages."""
import hashlib
import json
import random
import explicit_id_profile_research as e
import compact_explicit_directory_research as c
import compact_explicit_dictionary_research as d
from test_explicit_id_profile import fixture


def run(n=100000):
    cases=[(str(k)+'-'+kind,*fixture(n,k,kind)) for k,kind in ((1,'cycle'),(2,'cycle'),(2,'rare'),(2,'uniform'),(4,'cycle'),(256,'uniform'),(1024,'rare'))]
    raw,ids,keys=fixture(20000,1024,'cycle')
    keys=[(s,b'[123456789,1,0,"shared metadata prefix '+str(i).encode()+b'"]') for i,(s,_) in enumerate(keys)]
    raw=b''.join(e.REC.pack(keys[i][0],len(keys[i][1]))+keys[i][1] for i in ids)
    cases.append(('shared-prefix',raw,ids,keys))
    for kind,raw,ids,keys in cases:
        digest=hashlib.sha256(raw).digest(); n=len(ids)
        for wire,info in d.candidates(raw,(4096,65536)):
            v=d.View(wire,len(raw));v.verify(digest);rng=random.Random(921)
            ordinals=[0,n-1]+[rng.randrange(n) for _ in range(200)]
            for i in ordinals:
                if v.record_at(i)!=keys[ids[i]]:raise ValueError('query mismatch')
            print(json.dumps(dict(fixture=kind,notes=n,record_sha256=digest.hex(),queries=len(ordinals),bits_per_note=8*len(wire)/n,**info)),flush=True)


if __name__=='__main__':run()
