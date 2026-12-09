"""Unified experimental entropy family. Tag 34 is counting-sink only.

Every candidate contains all explicit record tokens and is checked by two
inverses. No production decoder or writer accepts this hypothetical tag.
"""
from collections import Counter
from contextlib import ExitStack
import hashlib
from pathlib import Path
import tempfile
import ghx
import ghx_paged as paged
import precision_research as p
import precision_inverse as pi
import context_precision_research as c
import context_precision_inverse as ci
import shared_models_research as s
import shared_models_inverse as si
from regional_models import CountingSink
import train_models
import validate_paged

TAG=34
# Preserve the existing separate wire grammars under an explicit dispatch byte.
# Candidate IDs are local to the experimental block, not production codec IDs.
VARIANTS=("precision","context","shared")
POLICIES=("precision","context","shared","unified")

def decode(payload,expected,independent=False):
    if not 2<=len(payload)<=ghx.MAX_BLOCK or not 0<expected<=ghx.MAX_BLOCK:
        raise ValueError("invalid experimental extent")
    variant=payload[0]
    if variant>=len(VARIANTS):raise ValueError("invalid experimental variant")
    inverses=(pi.columns,ci.columns,si.decode) if independent else (p.decode_columns,c.decode_columns,s.decode)
    return inverses[variant](payload[1:],expected)

def candidates(raw,use_context=True):
    if not 0<len(raw)<=ghx.MAX_BLOCK:raise ValueError("invalid source block")
    options=[]
    def add(variant,fn,mode=None):
        try:payload,stats=fn()
        except ValueError:return
        wire=bytes((variant,))+payload
        if len(wire)>ghx.MAX_BLOCK:return
        if decode(wire,len(raw))!=raw or decode(wire,len(raw),True)!=raw:
            raise ValueError("experimental inverse mismatch")
        options.append((wire,dict(stats),mode))
    add(0,lambda:p.columns(raw))
    if use_context:add(1,lambda:c.columns(raw))
    for mode in s.MODES:
        add(2,lambda mode=mode:s.encode(raw,mode,True,use_context),mode)
    return options

def choose(options,policy):
    if policy not in POLICIES:raise ValueError("invalid policy")
    eligible=[x for x in options if policy=="unified" or VARIANTS[x[0][0]]==policy]
    return min(eligible,key=lambda x:(len(x[0]),x[0])) if eligible else None

def evaluate(source,max_notes,use_context=True):
    source=Path(source);initial=train_models.fingerprint(source)
    report=validate_paged.validate(source,max_notes);ordered=hashlib.sha256()
    stats={k:Counter() for k in POLICIES};counts=Counter()
    with paged.PagedReader(source) as reader,ExitStack() as stack:
        if reader.revision!=8 or reader.base_revision!=4:
            raise ValueError("expected grouped base 4")
        states={}
        for policy in POLICIES:
            sink=CountingSink();sink.write(ghx.HEADER.pack(b"GHX1",8))
            pages=stack.enter_context(tempfile.TemporaryFile())
            entries=stack.enter_context(tempfile.TemporaryFile())
            states[policy]=(sink,paged.PageSpool(pages,entries,reader.page_rows,reader.indexed,True))
        for i in range(reader.block_count):
            codec,n,size,digest,payload=reader.block_payload(i)
            raw=reader.decode_payload(codec,payload,size)
            if ghx.digest(raw)!=digest:raise ValueError("source block hash mismatch")
            ordered.update(raw);counts[str(codec)]+=1
            bounds=[str(v) for v in reader.temporal[i]] if reader.indexed else None
            options=candidates(raw,use_context)
            for policy in POLICIES:
                selected=choose(options,policy);kind,data=codec,payload
                if selected is not None:
                    wire,modes,transform=selected
                    if len(wire)<len(payload):
                        kind,data=TAG,wire;stats[policy].update(modes)
                        stats[policy]["variant_"+VARIANTS[wire[0]]]+=1
                        stats[policy]["replaced_blocks"]+=1
                        if transform is not None:stats[policy]["transform_"+str(transform)]+=1
                sink,spool=states[policy];spool.append(sink.tell(),bounds)
                paged.write_block(sink,kind,n,size,digest,data,True)
        sizes={}
        for policy,(sink,spool) in states.items():
            spool.finish(sink,reader.root_chart,reader.total,group_width=reader.grouped.width)
            sizes[policy]=sink.tell()
        if ordered.hexdigest()!=report["record_sha256"]:raise ValueError("ordered digest mismatch")
    if train_models.fingerprint(source)!=initial:raise ValueError("source changed")
    baseline=source.stat().st_size
    choices={"existing":baseline,**sizes};winner=min(choices,key=lambda k:(choices[k],k!="existing",k))
    return {"actual_notes":report["actual_notes"],"source_bytes":baseline,"hypothetical_bytes":sizes,
            "best_policy":winner,"best_bytes":choices[winner],"source_codecs":dict(counts),
            "stats":{k:dict(v) for k,v in stats.items()},"record_sha256":report["record_sha256"],
            "published_archive":False}
