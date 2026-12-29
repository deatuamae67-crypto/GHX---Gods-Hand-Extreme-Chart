"""Run from repository root: python -m benchmarks.split_adaptive_codec."""
import json
import random
import statistics
import time
import zlib
import ghx_arithmetic
import ghx_rans
import ghx_split_adaptive_codec
import ghx_split_rans_hybrid_trial

def main():
    rng=random.Random(42)
    n=32768
    cases={"constant":bytes(n),"alternating":bytes([0,255])*(n//2),
           "uniform":bytes(rng.randrange(256) for _ in range(n)),
           "skewed":bytes(0 if rng.randrange(10) else rng.randrange(256) for _ in range(n)),
           "uint64":b"".join(i.to_bytes(8,"little") for i in range(n//8))}
    codecs=[("deflate",zlib.compress,lambda b,n:zlib.decompress(b))]
    for m in (ghx_arithmetic,ghx_rans,ghx_split_adaptive_codec,ghx_split_rans_hybrid_trial):
        codecs.append((m.__name__,m.encode,m.decode))
    for case,raw in cases.items():
        for name,enc,dec in codecs:
            et,dt=[],[]
            for _ in range(3):
                start=time.perf_counter()
                coded=enc(raw)
                et.append(time.perf_counter()-start)
                start=time.perf_counter()
                restored=dec(coded,len(raw))
                dt.append(time.perf_counter()-start)
                if restored!=raw:
                    raise RuntimeError("roundtrip failed")
            print(json.dumps({"case":case,"codec":name,"input_bytes":len(raw),
                "encoded_bytes":len(coded),"encode_seconds":statistics.median(et),
                "decode_seconds":statistics.median(dt)}),flush=True)

if __name__=="__main__":
    main()
