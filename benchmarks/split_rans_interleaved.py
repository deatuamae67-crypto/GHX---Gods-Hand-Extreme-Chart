"""Run from repository root with python -m benchmarks.split_rans_interleaved."""
import random
import time
import json
import ghx_rans
import ghx_split_rans_interleaved

def main():
    rng=random.Random(42)
    n=65536
    cases={"constant":b"x"*n,"alternating":bytes(i%2 for i in range(n)),
           "skewed":bytes(0 if rng.randrange(10) else rng.randrange(256) for _ in range(n)),
           "uniform":bytes(rng.randrange(256) for _ in range(n))}
    for name,data in cases.items():
        for codec in (ghx_rans,ghx_split_rans_interleaved):
            start=time.perf_counter()
            packed=codec.encode(data)
            encode_seconds=time.perf_counter()-start
            timings=[]
            for _ in range(5):
                start=time.perf_counter()
                decoded=codec.decode(packed,len(data))
                timings.append(time.perf_counter()-start)
                if decoded!=data:
                    raise RuntimeError("round trip mismatch")
            print(json.dumps({"case":name,"codec":codec.__name__,"bytes":len(packed),
                  "encode_seconds":encode_seconds,"decode_median_seconds":sorted(timings)[2]}))

if __name__=="__main__":
    main()
