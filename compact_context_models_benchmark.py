"""Compare exact tag-49..52 payload sizes on the same fixtures."""
import argparse
import hashlib
import json
import random
import wide_entropy_research as wide
import compact_wide_index_research as index
import wide_context_entropy_research as w
import compact_context_models_research as c
from test_wide_context_entropy import fixture

def run(n,queries):
    for k in (257,1024,4096):
        for kind in ('uniform','skewed','contextual','order2'):
            raw,ids,keys=fixture(n,k,kind);digest=hashlib.sha256(raw).digest()
            old=wide.candidates(raw);context=w.candidates(raw)
            for parent,info in old:
                stride=info['stride']
                compact,_=index.compact(parent,len(raw))
                earlier=[(49,parent),(50,compact)]
                paired=[]
                for original,m in context:
                    if m['stride']!=stride:continue
                    earlier.append((51,original))
                    item=c.compact(original,len(raw))
                    if item is not None:paired.append((item[0],item[1]))
                if not paired:raise ValueError('no compact context candidate')
                wire,meta=min(paired,key=lambda p:len(p[0]))
                v=c.View(wire,len(raw));v.verify(digest)
                if c.decode(wire,len(raw))!=raw:raise ValueError('inverse mismatch')
                rng=random.Random(921)
                ordinals=[0,n-1]+[rng.randrange(n) for _ in range(queries)]
                for i in ordinals:
                    if v.record_at(i)!=keys[ids[i]]:raise ValueError('ordinal mismatch')
                selected,best=min(earlier+[(52,wire)],key=lambda p:(len(p[1]),p[0]))
                print(json.dumps(dict(k=k,fixture=kind,notes=n,stride=stride,
                    tag49_bytes=len(parent),tag50_bytes=len(compact),
                    tag51_bytes=min(len(p) for t,p in earlier if t==51),
                    tag52_bytes=len(wire),selected=selected,best_bytes=len(best),
                    best_bits_per_note=8*len(best)/n,queries=len(ordinals),
                    record_sha256=digest.hex(),verified=True,model_metadata=meta)),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--notes',type=int,default=100000)
    p.add_argument('--queries',type=int,default=200)
    a=p.parse_args()
    if not 4096<=a.notes<=100000 or not 1<=a.queries<=10000:p.error('bounded benchmark')
    run(a.notes,a.queries)
