"""Paired exact-output comparison with and without encoder-only byte cache."""
import hashlib
import json
from time import perf_counter
import adaptive_explicit_pages_research as pages
import explicit_occurrence_conformance as occurrence
from test_explicit_id_profile import fixture


def run(n=100000):
    for k,kind in ((1,'cycle'),(2,'cycle'),(2,'rare'),(2,'uniform'),(4,'cycle'),(256,'uniform'),(1024,'rare')):
        raw,ids,keys=fixture(n,k,kind); digest=hashlib.sha256(raw).digest()
        results=[]
        for budget in (0,4<<20):
            start=perf_counter();tag,wire,info=pages.choose(raw,cache_bytes=budget);elapsed=perf_counter()-start
            results.append((tag,wire,info,elapsed))
        old,new=results
        if old[:2]!=new[:2] or old[2]['trials']!=new[2]['trials']:raise ValueError('cache changed selected payload or trials')
        tag,wire,info,elapsed=new
        report=occurrence.compare_records(occurrence.OccurrenceScan([(tag,n,len(raw),digest,wire)],n,n),(keys[i] for i in ids))
        print(json.dumps(dict(k=k,fixture=kind,notes=n,payload_bytes=len(wire),stride=info['stride'],
              uncached_seconds=old[3],cached_seconds=elapsed,uncached_calls=old[2]['compression_cache']['misses'],
              cache=info['compression_cache'],wire_sha256=hashlib.sha256(wire).hexdigest(),
              occurrences=report['explicit_occurrences'],exact=True)),flush=True)

if __name__=='__main__':run()
