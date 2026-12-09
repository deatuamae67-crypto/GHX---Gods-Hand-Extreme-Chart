"""Research-only regional trained model cost comparison; publishes no new format."""
import argparse
from collections import Counter
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import tempfile
from time import perf_counter
import ghx
import ghx_paged as paged
import ghx_trained as trained
import train_models
import validate_paged


class CountingSink:
    """Exact serialization length; no experimental wire archive is published."""
    def __init__(self):self.position=0
    def tell(self):return self.position
    def write(self,data):
        n=len(data);self.position+=n;return n


def region(index,blocks,groups):
    return index*groups//blocks


def evaluate(source,max_notes=ghx.DEFAULT_LIMIT,groups=(1,2,4,8)):
    source=Path(source)
    if not groups or any(type(k) is not int or k not in (1,2,4,8) for k in groups):
        raise ValueError("regional model counts must be 1, 2, 4 or 8")
    initial=train_models.fingerprint(source)
    report=validate_paged.validate(source,max_notes)
    start=perf_counter()
    with paged.PagedReader(source) as reader:
        if reader.revision!=4:raise ValueError("regional experiment requires revision 4")
        blocks=reader.block_count
        choices=sorted({1}|{k for k in groups if k<=blocks})
        largest=max(choices)
        counts=[[[0]*256 for _ in range(5)] for _ in range(largest)]
        def raw_block(i):
            codec,n,size,digest,payload=reader.block_payload(i)
            raw=reader.decode_payload(codec,payload,size)
            if ghx.digest(raw)!=digest:raise ValueError("source block hash mismatch")
            return codec,n,size,digest,payload,raw
        for i in range(blocks):
            *_,raw=raw_block(i)
            try:_,streams=trained.columns(raw)
            except ValueError:continue
            for hist,data in zip(counts[region(i,blocks,largest)],streams):
                for b,n in Counter(data).items():hist[b]+=n
        banks={}
        for k in choices:
            step=largest//k
            banks[k]=[[trained.normalize([sum(counts[g][c][b] for g in range(j*step,(j+1)*step))
                                           for b in range(256)]) for c in range(5)] for j in range(k)]
        # floor(i*K/B)//(K/k) == floor(i*k/B) for dyadic K/k.
        # Assignment is implicit from block ordinal; no per-block selector.
        with ExitStack() as stack:
            states={}
            for k in choices:
                sink=CountingSink();sink.write(ghx.HEADER.pack(b"GHX1",5))
                pages=stack.enter_context(tempfile.TemporaryFile())
                entries=stack.enter_context(tempfile.TemporaryFile())
                # A single bank exactly matches revision 5. Multiple banks
                # use a hypothetical nested root, counted but never published.
                models=banks[k][0] if k==1 else banks[k]
                spool=paged.PageSpool(pages,entries,reader.page_rows,reader.indexed,True,models)
                states[k]=[sink,spool,0,0]
            ordered=hashlib.sha256()
            for i in range(blocks):
                codec,n,size,digest,payload,raw=raw_block(i);ordered.update(raw)
                try:columns=trained.columns(raw)
                except ValueError:columns=None
                bounds=[str(x) for x in reader.temporal[i]] if reader.indexed else None
                for k,(sink,spool,used,saved) in states.items():
                    kind,stored=codec,payload
                    if columns is not None:
                        model=banks[k][region(i,blocks,k)]
                        alternative=trained.encode_columns(*columns,model)
                        if len(alternative)<len(payload):
                            # Both decoders must reproduce the exact raw bytes.
                            if (trained.decode(alternative,size,model,ghx.decompress)!=raw or
                                validate_paged.trained(alternative,size,model)!=raw):
                                raise ValueError("regional inverse mismatch")
                            kind,stored=27,alternative
                            states[k][2]+=1;states[k][3]+=len(payload)-len(stored)
                    spool.append(sink.tell(),bounds)
                    paged.write_block(sink,kind,n,size,digest,stored,True)
            if ordered.hexdigest()!=report["record_sha256"]:raise ValueError("record digest changed")
            results=[]
            for k,(sink,spool,used,saved) in states.items():
                spool.finish(sink,reader.chart,reader.total)
                results.append({"banks":k,"candidate_bytes":sink.tell(),"trained_blocks":used,
                    "payload_bytes_saved":saved,"wire_status":"revision5" if k==1 else "hypothetical"})
    if train_models.fingerprint(source)!=initial:raise ValueError("source changed")
    before=source.stat().st_size
    best=min([{"banks":0,"candidate_bytes":before,"wire_status":"revision4"}]+results,
             key=lambda x:(x["candidate_bytes"],x["banks"]))
    return {"actual_notes":report["actual_notes"],"blocks":blocks,"source_bytes":before,
            "candidates":results,"smallest_cost":best,"elapsed_seconds":perf_counter()-start,
            "record_sha256":report["record_sha256"],"inverses_checked":True,"published_archive":False}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("source")
    p.add_argument("--max-notes",type=int,default=ghx.DEFAULT_LIMIT)
    p.add_argument("--groups",nargs="+",type=int,default=[1,2,4,8])
    a=p.parse_args()
    print(json.dumps(evaluate(a.source,a.max_notes,tuple(a.groups)),indent=2))

if __name__=="__main__":main()
