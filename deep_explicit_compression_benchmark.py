"""Reproducible bounded chain comparison on packed explicit IDs."""
import json
import random
from time import perf_counter
import extended_explicit_id_research as codecs
import deep_explicit_compression_research as deep


def pack(ids,width):
    out=bytearray(); acc=bits=0
    for symbol in ids:
        acc |= symbol << bits; bits += width
        while bits >= 8:
            out.append(acc & 255); acc >>= 8; bits -= 8
    if bits: out.append(acc)
    return bytes(out)


def fixture(k,kind,n=65536):
    rng=random.Random(921); ids=list(range(k)); width=max(1,(k-1).bit_length())
    while len(ids)<n:
        i=len(ids)
        ids.append(i%k if kind=='cycle' else
                   (rng.randrange(k) if rng.randrange(1000)==0 else 0) if kind=='rare' else
                   (i%4 if (i//4096)%2==0 else rng.randrange(k)) if kind=='mixed' else rng.randrange(k))
    return pack(ids,width)


def run():
    for k,kind in ((1,'cycle'),(2,'cycle'),(2,'rare'),(2,'uniform'),(4,'cycle'),(17,'rare'),
                   (256,'uniform'),(1024,'rare'),(256,'mixed'),(4096,'rare')):
        raw=fixture(k,kind); start=perf_counter(); result=deep.search(raw,codecs)
        print(json.dumps(dict(k=k,kind=kind,notes=65536,seconds=perf_counter()-start,**result)),flush=True)


if __name__=='__main__': run()
