"""Run with python -m benchmarks.split_select_trial."""
from array import array
import json
import random
import sys
import time
from ghx_split_select_trial import SampledSelect

def main():
    rng=random.Random(42)
    for step in (1,4,16):
        positions=[i*step for i in range(32768)]
        bits=positions[-1]+1
        raw=bytearray((bits+7)//8)
        for p in positions:
            raw[p//8]|=1<<(p%8)
        queries=[rng.randrange(len(positions)) for _ in range(100000)]
        for name,build in (("explicit",lambda:array("I",positions)),
                           ("sampled",lambda:SampledSelect(raw,bits))):
            start=time.perf_counter()
            index=build()
            build_time=time.perf_counter()-start
            if name=="explicit":
                memory=sys.getsizeof(index)
            else:
                memory=(sys.getsizeof(index)+sys.getsizeof(index.__dict__)
                        +sys.getsizeof(index.data)+sys.getsizeof(index.samples)
                        +sys.getsizeof(index.sparse)
                        +sum(sys.getsizeof(k)+sys.getsizeof(v) for k,v in index.sparse.items()))
            expected=[positions[i] for i in queries]
            times=[]
            for _ in range(5):
                start=time.perf_counter()
                actual=[index[i] for i in queries]
                times.append(time.perf_counter()-start)
                if actual!=expected:
                    raise RuntimeError("select mismatch")
            print(json.dumps({"step":step,"index":name,"estimated_resident_bytes":memory,
                              "build_seconds":build_time,"median_lookup_seconds":sorted(times)[2],
                              "queries":len(queries)}))

if __name__=="__main__":
    main()
