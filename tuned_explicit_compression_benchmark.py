"""Reproduce the ordinary byte-component parameter search."""
import hashlib
import json
import random
from time import perf_counter
import explicit_id_profile_research as base
import extended_explicit_id_research as codecs
import tuned_explicit_compression as tuned


def run():
    for k,kind in ((1,'cycle'),(2,'cycle'),(2,'rare'),(2,'uniform'),(4,'cycle'),(17,'rare'),(256,'uniform'),(1024,'rare')):
        rng=random.Random(921);n=65536;ids=list(range(k));width=max(1,(k-1).bit_length())
        while len(ids)<n:
            ids.append(len(ids)%k if kind=='cycle' else (rng.randrange(k) if rng.randrange(1000)==0 else 0) if kind=='rare' else rng.randrange(k))
        raw=base.pack_ids(ids,width)
        start=perf_counter();old=codecs.stored(raw);middle=perf_counter()
        new=tuned.stored(raw);end=perf_counter()
        if len(new[1])>len(old[1]) or codecs.unpack(new[0],new[1],len(raw))!=raw:
            raise ValueError('component regression')
        print(json.dumps(dict(k=k,kind=kind,notes=n,width=width,raw=len(raw),
              baseline=len(old[1]),tuned=len(new[1]),oldmode=old[0],newmode=new[0],
              old_seconds=middle-start,new_seconds=end-middle,sha256=hashlib.sha256(raw).hexdigest())),flush=True)


if __name__=='__main__':run()
