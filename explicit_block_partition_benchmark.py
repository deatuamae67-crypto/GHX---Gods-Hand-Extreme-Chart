"""Measure exact compact block headers and precompression ID bytes.

Not a complete GHX size benchmark: dictionary, page and index costs excluded.
"""
import hashlib
import json
import random
from time import perf_counter
import explicit_block_partition as p


def var_size(n):
    return max(1,(n.bit_length()+6)//7)


def fixture(kind,n):
    rng=random.Random(921)
    for i in range(n):
        section=i//10000 if kind=='sections' else 0
        symbol=0 if kind=='identical' else i if kind=='unique' else rng.randrange(256) if kind=='uniform' else i%4
        note=b'[%d,1,0]'%symbol
        yield p.REC.pack(section,len(note))+note


def batches(records,span):
    for i in range(0,len(records),span):
        batch=records[i:i+span]
        yield b''.join(batch),len(batch)


def measure(records,span,merge,target=p.DEFAULT_TARGET,key_limit=p.MAX_KEYS):
    digest=hashlib.sha256();blocks=notes=header=bits=packed=maximum=0
    widths={};start=perf_counter()
    for raw,count in p.partition(batches(records,span),target=target,key_limit=key_limit,merge=merge):
        digest.update(raw);blocks+=1;notes+=count;maximum=max(maximum,len(raw))
        # GHX revision-4 compact block header: codec, row count varint,
        # raw byte count varint, 32-byte SHA-256. No stored-size field.
        header+=1+var_size(count)+var_size(len(raw))+32
        pos=0;keys=set();seen=0
        while pos<len(raw):
            section,n=p.REC.unpack_from(raw,pos);end=pos+8+n
            keys.add((section,raw[pos+8:end]));pos=end;seen+=1
        assert seen==count and len(keys)<=key_limit
        w=max(1,(len(keys)-1).bit_length());widths[w]=widths.get(w,0)+count
        bits+=count*w
        # All full 65536-slot pages are byte aligned for each legal width.
        packed+=(count*w+7)//8
    assert notes==len(records) and digest.digest()==hashlib.sha256(b''.join(records)).digest()
    return dict(blocks=blocks,notes=notes,header_bytes=header,logical_id_bits=bits,packed_id_bytes=packed,
                max_raw_block_bytes=maximum,width_counts=widths,record_sha256=digest.hexdigest(),seconds=perf_counter()-start)


def run(n=100000):
    for kind in ('identical','uniform','unique','sections'):
        records=list(fixture(kind,n))
        for span in (256,4096):
            before=measure(records,span,False);after=measure(records,span,True)
            print(json.dumps(dict(fixture=kind,source_rows=span,before=before,after=after)),flush=True)

if __name__=='__main__':run()
