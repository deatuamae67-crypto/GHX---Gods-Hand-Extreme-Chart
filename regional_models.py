"""Research-only whole-archive cost of regional and adaptive trained banks.

No new GHX wire revision or codec is published by this experiment.
"""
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
from ghx_sections import SectionCopy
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


def select_models(columns,banks):
    """Compare every bank and an independently selected bank per column.

    For a fixed bank count <=8, the proposed block selector is one byte.
    Five 3-bit column selectors fit in two bytes; unused high bit is zero.
    The rest of the payload uses the current trained column grammar.
    """
    rows,streams=columns
    encodings=[trained.encode_columns(rows,streams,bank) for bank in banks]
    bank_id=min(range(len(banks)),key=lambda i:(len(encodings[i]),i))
    block=bytes((bank_id,))+encodings[bank_id]
    choices=[]
    for j,data in enumerate(streams):
        # The trained column chooses raw, DEFLATE or rANS by complete
        # descriptor+payload size. For rANS the descriptor cost is
        # monotone in payload length, so the smallest stream suffices.
        choices.append(min(range(len(banks)),key=lambda i:(len(trained.encode_stream(data,banks[i][j])),i)))
    mixed=[banks[i][j] for j,i in enumerate(choices)]
    selector=sum(i<<(3*j) for j,i in enumerate(choices))
    column=selector.to_bytes(2,"little")+trained.encode_columns(rows,streams,mixed)
    return encodings,block,column


def decode_selected(payload,size,banks,mode,independent=False):
    """Reference experimental inverse, including strict selector checks."""
    if mode=="block":
        if len(payload)<2 or payload[0]>=len(banks):raise ValueError("invalid block bank selector")
        models=banks[payload[0]];data=payload[1:]
    elif mode=="column":
        if len(payload)<3:raise ValueError("truncated column bank selector")
        bits=int.from_bytes(payload[:2],"little")
        ids=[(bits>>(3*j))&7 for j in range(5)]
        if bits>>15 or any(i>=len(banks) for i in ids):raise ValueError("invalid column bank selector")
        models=[banks[i][j] for j,i in enumerate(ids)];data=payload[2:]
    else:raise ValueError("unknown selector mode")
    return validate_paged.trained(data,size,models) if independent else trained.decode(data,size,models,ghx.decompress)


def evaluate(source,max_notes=ghx.DEFAULT_LIMIT,groups=(1,2,4,8),adaptive=False):
    source=Path(source)
    if not groups or any(type(k) is not int or k not in (1,2,4,8) for k in groups):
        raise ValueError("regional model counts must be 1, 2, 4 or 8")
    initial=train_models.fingerprint(source)
    report=validate_paged.validate(source,max_notes)
    start=perf_counter()
    with paged.PagedReader(source) as reader:
        if reader.revision not in (4,6):raise ValueError("regional experiment requires revision 4 or 6")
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
        # Keep the existing implicit region assignment and add optional
        # adaptive choices. All modes include bank metadata and offsets.
        with ExitStack() as stack:
            states={}
            for k in choices:
                for mode in (("implicit","block","column","hybrid") if adaptive and k>1 else ("implicit",)):
                    sink=CountingSink();sink.write(ghx.HEADER.pack(b"GHX1",7 if reader.revision==6 else 5))
                    pages=stack.enter_context(tempfile.TemporaryFile())
                    entries=stack.enter_context(tempfile.TemporaryFile())
                    models=banks[k][0] if k==1 else banks[k]
                    spool=paged.PageSpool(pages,entries,reader.page_rows,reader.indexed,True,models)
                    states[k,mode]=[sink,spool,0,0,0,Counter()]
            ordered=hashlib.sha256()
            for i in range(blocks):
                codec,n,size,digest,payload,raw=raw_block(i);ordered.update(raw)
                try:columns=trained.columns(raw)
                except ValueError:columns=None
                bounds=[str(x) for x in reader.temporal[i]] if reader.indexed else None
                for k in choices:
                    modes=("implicit","block","column","hybrid") if adaptive and k>1 else ("implicit",)
                    if columns is not None:
                        model=banks[k][region(i,blocks,k)]
                        if len(modes)>1:
                            all_payloads,block,column=select_models(columns,banks[k])
                            proposals={"implicit":all_payloads[region(i,blocks,k)],"block":block,"column":column}
                        else:proposals={"implicit":trained.encode_columns(*columns,model)}
                    else:proposals={}
                    for mode in modes:
                        state=states[k,mode];sink,spool=state[:2]
                        kind,stored=codec,payload
                        selected=min(proposals,key=lambda x:(len(proposals[x]),{"implicit":0,"block":1,"column":2}[x])) if mode=="hybrid" and proposals else mode
                        alternative=proposals.get(selected)
                        if alternative is not None and len(alternative)<len(payload):
                            if selected=="implicit":
                                a=trained.decode(alternative,size,model,ghx.decompress)
                                b=validate_paged.trained(alternative,size,model)
                            else:
                                a=decode_selected(alternative,size,banks[k],selected)
                                b=decode_selected(alternative,size,banks[k],selected,True)
                            if a!=raw or b!=raw:raise ValueError("regional inverse mismatch")
                            # 28/29 are hypothetical one-byte tags, used ONLY
                            # in the counting sink; never emit a real archive.
                            kind,stored={"implicit":27,"block":28,"column":29}[selected],alternative
                            state[2]+=1;state[3]+=len(payload)-len(stored)
                            state[4]+={"implicit":0,"block":1,"column":2}[selected]
                            state[5][selected]+=1
                        spool.append(sink.tell(),bounds)
                        paged.write_block(sink,kind,n,size,digest,stored,True)
            if ordered.hexdigest()!=report["record_sha256"]:raise ValueError("record digest changed")
            results=[]
            for (k,mode),(sink,spool,used,saved,selectors,assignments) in states.items():
                spool.finish(sink,reader.root_chart,reader.total,SectionCopy(reader.sections) if reader.revision==6 else None)
                results.append({"banks":k,"assignment":mode,"candidate_bytes":sink.tell(),"trained_blocks":used,
                    "payload_bytes_saved":saved,"selector_bytes":selectors,"selected_assignments":dict(assignments),
                    "wire_status":("revision7" if reader.revision==6 else "revision5") if k==1 else "hypothetical"})
        source_revision=reader.revision
    if train_models.fingerprint(source)!=initial:raise ValueError("source changed")
    before=source.stat().st_size
    base={"banks":0,"assignment":"none","candidate_bytes":before,"wire_status":f"revision{source_revision}"}
    best=min([base]+results,key=lambda x:(x["candidate_bytes"],x["banks"],x["assignment"]))
    production=min([base]+[x for x in results if x["banks"]==1],key=lambda x:(x["candidate_bytes"],x["banks"]))
    return {"actual_notes":report["actual_notes"],"blocks":blocks,"source_bytes":before,
            "source_revision":source_revision,"candidates":results,"smallest_cost":best,
            "smallest_production_cost":production,"hypothetical_gain_bytes":production["candidate_bytes"]-best["candidate_bytes"],
            "elapsed_seconds":perf_counter()-start,"record_sha256":report["record_sha256"],
            "inverses_checked":True,"published_archive":False}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("source")
    p.add_argument("--max-notes",type=int,default=ghx.DEFAULT_LIMIT)
    p.add_argument("--groups",nargs="+",type=int,default=[1,2,4,8])
    p.add_argument("--adaptive",action="store_true",help="also measure per-block and per-column selection")
    a=p.parse_args()
    print(json.dumps(evaluate(a.source,a.max_notes,tuple(a.groups),a.adaptive),indent=2))

if __name__=="__main__":main()
