"""Bounded component comparison on individually packed identifier pages."""
import json
from time import perf_counter
import extended_explicit_id_research as codecs
from deep_explicit_compression_benchmark import fixture
import alternate_deflate_research as alt


def run():
    lib=alt.library()
    for k,kind in ((1,'cycle'),(2,'cycle'),(2,'rare'),(2,'uniform'),(4,'cycle'),(17,'rare'),(256,'uniform'),(1024,'rare'),(256,'mixed'),(4096,'rare')):
        raw=fixture(k,kind);start=perf_counter();_,info=alt.select(raw,codecs,lib)
        print(json.dumps(dict(k=k,kind=kind,notes=65536,raw_bytes=len(raw),seconds=perf_counter()-start,**info)),flush=True)

if __name__=='__main__':run()
