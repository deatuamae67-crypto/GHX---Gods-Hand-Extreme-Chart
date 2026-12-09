"""Research-only GHX structural overhead, retaining every full SHA-256."""
import argparse
import base64
from collections import Counter
import hashlib
import json
from pathlib import Path
import struct
import tempfile
import zlib
import ghx
import ghx_columns as c
import ghx_binary as binary
import ghx_paged as paged
import ghx_trained as trained
from ghx_sections import SectionCopy
from regional_models import CountingSink
import train_models
import validate_paged

GROUP_ENTRY=struct.Struct("<QII32s")
GROUP_WIDTHS=(16,64,256)
BANK_MODES=("json","u16","packed12","sparse","modal")
MAX_GROUP=8<<20

def encode_bank(models,mode):
    trained.check_models(models)
    if mode=="json":return models
    out=bytearray()
    for f in models:
        if mode=="u16":out+=struct.pack("<256H",*f)
        elif mode=="packed12":out+=binary.bits([n-1 for n in f],12)
        elif mode in ("sparse","modal"):
            base=1 if mode=="sparse" else min(Counter(f),key=lambda n:(-f.count(n),n))
            if mode=="modal":c.put(out,base)
            pairs=[(i,n) for i,n in enumerate(f) if n!=base]
            c.put(out,len(pairs));last=-1
            for i,n in pairs:
                c.put(out,i-last);c.put(out,c.signed(n-base));last=i
        else:raise ValueError("unknown bank mode")
    return {"encoding":mode,"data":base64.b64encode(out).decode("ascii")}

def decode_bank(value):
    if type(value) is list:return trained.check_models(value)
    if type(value) is not dict or set(value)!={"encoding","data"}:raise ValueError("invalid bank wrapper")
    mode=value["encoding"];text=value["data"]
    if mode not in BANK_MODES[1:] or type(text) is not str or len(text)>16384:raise ValueError("invalid bank encoding")
    raw=base64.b64decode(text,validate=True)
    if base64.b64encode(raw).decode("ascii")!=text:raise ValueError("noncanonical base64")
    cur=c.Cursor(raw);models=[]
    for _ in range(5):
        if mode=="u16":f=list(struct.unpack("<256H",cur.take(512)))
        elif mode=="packed12":f=[n+1 for n in binary.unbits(cur,256,12)]
        else:
            base=1 if mode=="sparse" else cur.var()
            if not 1<=base<=4096:raise ValueError("invalid base frequency")
            count=cur.var()
            if count>256:raise ValueError("invalid exception count")
            f=[base]*256;last=-1
            for _ in range(count):
                gap=cur.var();n=base+c.unsign(cur.var());i=last+gap
                if not gap or i>=256 or n==base or not 1<=n<=4096:raise ValueError("invalid frequency exception")
                f[i]=n;last=i
        models.append(f)
    if not cur.done():raise ValueError("trailing model bytes")
    return trained.check_models(models)

def encode_group(entries):
    """Absolute first payload position; infer later positions from lengths."""
    if not 1<=len(entries)<=256:raise ValueError("invalid directory group rows")
    out=bytearray();c.put(out,entries[0][0]);previous=0;pos=entries[0][0]
    for offset,first,stored,raw,h in entries:
        if offset!=pos or not previous<first<2**64 or not 0<stored<=raw<=paged.PAGE_BYTES_MAX or len(h)!=32:
            raise ValueError("invalid source directory entry")
        c.put(out,first-previous);c.put(out,stored);c.put(out,raw-stored);out+=h
        previous=first;pos+=stored
    if len(out)>MAX_GROUP:raise ValueError("directory group exceeds limit")
    return bytes(out)

def decode_group(data,count):
    if not 1<=count<=256 or not 0<len(data)<=MAX_GROUP:raise ValueError("invalid directory group")
    cur=c.Cursor(data);pos=cur.var();first=0;rows=[]
    for _ in range(count):
        delta=cur.var();stored=cur.var();raw=stored+cur.var()
        first+=delta
        if not delta or first>=2**64 or not 0<stored<=raw<=paged.PAGE_BYTES_MAX or pos+stored>=2**64:
            raise ValueError("invalid reconstructed directory entry")
        rows.append((pos,first,stored,raw,cur.take(32)));pos+=stored
    if not cur.done():raise ValueError("trailing directory group bytes")
    return rows

def read_group(payload,stored,raw,digest,count):
    if not 0<stored<=raw<=MAX_GROUP or len(payload)!=stored or ghx.digest(payload)!=digest:
        raise ValueError("invalid directory group digest/extent")
    return decode_group(paged.expand(payload,raw,stored<raw),count)

def directory_cost(reader,width):
    """Serialize a hypothetical group table and payloads, verify exact rows.

    Root digest covers fixed-size group entries; every group entry holds
    a full SHA-256 of stored group bytes; each page keeps its full hash.
    """
    if width not in GROUP_WIDTHS:raise ValueError("invalid group width")
    groups=(reader.page_count+width-1)//width
    table_bytes=groups*GROUP_ENTRY.size
    digest=hashlib.sha256();offset=table_bytes
    with tempfile.TemporaryFile() as table,tempfile.TemporaryFile() as body:
        for i in range(0,reader.page_count,width):
            rows=[reader.entry(j) for j in range(i,min(i+width,reader.page_count))]
            raw=encode_group(rows);packed=zlib.compress(raw,9)
            stored=packed if len(packed)<len(raw) else raw
            entry=GROUP_ENTRY.pack(offset,len(stored),len(raw),ghx.digest(stored))
            digest.update(entry);table.write(entry);body.write(stored);offset+=len(stored)
        table.seek(0);body.seek(0);position=table_bytes;checked=hashlib.sha256()
        for i in range(groups):
            entry=ghx.exact_read(table,GROUP_ENTRY.size);checked.update(entry)
            pos,stored,raw,h=GROUP_ENTRY.unpack(entry)
            if pos!=position or not 0<stored<=raw<=MAX_GROUP:raise ValueError("invalid group table extent")
            count=min(width,reader.page_count-i*width)
            decoded=read_group(ghx.exact_read(body,stored),stored,raw,h,count)
            if decoded!=[reader.entry(j) for j in range(i*width,i*width+count)]:
                raise ValueError("group inverse mismatch")
            position+=stored
        if table.read(1) or body.read(1) or position!=offset or checked.digest()!=digest.digest():
            raise ValueError("directory reconstruction mismatch")
    return offset,digest.hexdigest()

def evaluate(source,max_notes=ghx.DEFAULT_LIMIT,widths=GROUP_WIDTHS):
    source=Path(source);initial=train_models.fingerprint(source)
    if any(type(w) is not int or w not in GROUP_WIDTHS for w in widths):raise ValueError("invalid group widths")
    report=validate_paged.validate(source,max_notes)
    results=[]
    with paged.PagedReader(source) as reader:
        if reader.revision not in (4,5,6,7):raise ValueError("requires compact paged revision 4/5/6/7")
        base=reader.manifest;old_directory=reader.page_count*paged.ENTRY.size
        layouts=[(0,old_directory,base["directory_sha256"])]
        for width in sorted(set(widths)):
            length,digest=directory_cost(reader,width);layouts.append((width,length,digest))
        bank_modes=BANK_MODES if reader.models is not None else ("json",)
        banks={}
        if reader.models is not None:
            for mode in bank_modes:
                value=encode_bank(reader.models,mode)
                if decode_bank(value)!=reader.models:raise ValueError("model bank inverse mismatch")
                banks[mode]=value
        for width,length,digest in layouts:
            for mode in bank_modes:
                root=dict(base);root["directory_sha256"]=digest
                if width:root["directory_groups"]=width
                if reader.models is not None:root["models"]=banks[mode]
                sink=CountingSink();sink.position=reader.directory+length
                if reader.revision in (6,7):root.update(SectionCopy(reader.sections).finish(sink))
                data=ghx.encode_json(root).encode("utf-8")
                if len(data)>ghx.manifest_budget():raise ValueError("root exceeds budget")
                stored=paged.envelope(data)
                result={"group_width":width,"bank_mode":mode,"candidate_bytes":sink.tell()+len(stored)+ghx.FOOTER.size,
                        "directory_bytes":length,"root_bytes":len(stored),
                        "directory_saving":old_directory-length,"wire_status":"hypothetical" if width or mode!="json" else "canonical_rewrite"}
                results.append(result)
        # Blocks and page payloads retain their original bytes and positions.
        # Full source validation already checked all individual raw records.
        baseline={"group_width":0,"bank_mode":"original","candidate_bytes":source.stat().st_size,"wire_status":"production"}
        pages=reader.page_count;revision=reader.revision
    if train_models.fingerprint(source)!=initial:raise ValueError("source changed")
    best=min([baseline]+results,key=lambda x:x["candidate_bytes"])
    return {"revision":revision,"actual_notes":report["actual_notes"],"pages":pages,
            "source_bytes":baseline["candidate_bytes"],"candidates":results,"smallest_cost":best,
            "record_sha256":report["record_sha256"],"all_full_hashes_preserved":True,
            "published_archive":False}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("source")
    p.add_argument("--max-notes",type=int,default=ghx.DEFAULT_LIMIT)
    p.add_argument("--group-widths",type=int,nargs="+",default=GROUP_WIDTHS)
    a=p.parse_args();print(json.dumps(evaluate(a.source,a.max_notes,tuple(a.group_widths)),indent=2))
if __name__=="__main__":main()
