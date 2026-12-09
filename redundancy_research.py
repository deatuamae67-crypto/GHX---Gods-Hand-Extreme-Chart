"""Experimental GXR0 byte envelope. Not a GHX revision or note grammar."""
import bz2
import hashlib
import os
from pathlib import Path
import struct
import tempfile
import zlib
import ghx
import ghx_lzma

HEADER=struct.Struct("<4sIQ")
FRAME=struct.Struct("<BII32s")
FOOTER=struct.Struct("<4sQ32s")
WIDTHS=(65536,1048576,8388608)
CODECS=(0,1,2,7,21)

def choose(data):
    candidates=[(0,data),(1,zlib.compress(data,9)),(2,bz2.compress(data,9)),
                (21,ghx_lzma.encode(data,6))]
    if ghx.zstd is not None:
        for level in (3,19):
            packed=ghx.zstd.ZstdCompressor(level=level,write_checksum=True).compress(data)
            if ghx.zstd.get_frame_parameters(packed).window_size<=ghx.MAX_BLOCK:
                candidates.append((7,packed))
    return min(candidates,key=lambda x:(len(x[1]),x[0]))

def decode(codec,payload,n):
    if codec not in CODECS:raise ValueError("invalid envelope codec")
    return ghx_lzma.decode(payload,n) if codec==21 else ghx.decompress(codec,payload,n)

def file_digest(path):
    h=hashlib.sha256()
    with open(path,"rb") as f:
        for chunk in iter(lambda:f.read(1<<20),b""):h.update(chunk)
    return h.hexdigest()

def walk(path,max_bytes,emit=None):
    if type(max_bytes) is not int or not 0<=max_bytes<2**63:raise ValueError("invalid byte budget")
    with open(path,"rb") as f:
        tag,width,size=HEADER.unpack(ghx.exact_read(f,HEADER.size))
        if tag!=b"GXR0" or width not in WIDTHS or not 0<size<=max_bytes:raise ValueError("invalid envelope header or budget")
        h=hashlib.sha256();seen=count=0
        while seen<size:
            codec,n,stored,digest=FRAME.unpack(ghx.exact_read(f,FRAME.size))
            if n!=min(width,size-seen) or not 0<stored<=n:raise ValueError("invalid chunk extent")
            raw=decode(codec,ghx.exact_read(f,stored),n)
            if ghx.digest(raw)!=digest:raise ValueError("chunk hash mismatch")
            h.update(raw);seen+=n;count+=1
            if emit is not None:emit(raw)
        tag,n,digest=FOOTER.unpack(ghx.exact_read(f,FOOTER.size))
        if tag!=b"GXRE" or n!=count or digest!=h.digest() or f.read(1):raise ValueError("invalid envelope footer")
        return h.hexdigest()

def pack(source,dest,width):
    source=Path(source);dest=Path(dest);ghx.distinct(source,dest)
    if dest.exists() or dest.is_symlink():raise ValueError("destination exists")
    if type(width) is not int or width not in WIDTHS:raise ValueError("invalid chunk width")
    size=source.stat().st_size
    if not 0<size<2**63:raise ValueError("invalid source extent")
    with tempfile.TemporaryDirectory(prefix=".gxr-",dir=dest.parent) as tmp:
        target=Path(tmp)/"candidate.gxr";h=hashlib.sha256();count=seen=0
        with source.open("rb") as src,target.open("wb") as out:
            out.write(HEADER.pack(b"GXR0",width,size))
            while seen<size:
                raw=ghx.exact_read(src,min(width,size-seen));codec,data=choose(raw)
                if decode(codec,data,len(raw))!=raw:raise ValueError("envelope codec mismatch")
                out.write(FRAME.pack(codec,len(raw),len(data),ghx.digest(raw)));out.write(data)
                h.update(raw);count+=1;seen+=len(raw)
            if src.read(1):raise ValueError("source grew")
            out.write(FOOTER.pack(b"GXRE",count,h.digest()));out.flush();os.fsync(out.fileno())
        if walk(target,size)!=h.hexdigest() or file_digest(source)!=h.hexdigest():
            raise ValueError("source or envelope changed")
        os.link(target,dest)
    return {"bytes":dest.stat().st_size,"source_bytes":size,"chunks":count,"source_sha256":h.hexdigest(),"verified":True}

def restore(source,dest,max_bytes):
    dest=Path(dest);ghx.distinct(source,dest)
    if dest.exists() or dest.is_symlink():raise ValueError("destination exists")
    with tempfile.TemporaryDirectory(prefix=".gxr-restore-",dir=dest.parent) as tmp:
        target=Path(tmp)/"restored.ghx"
        with target.open("wb") as out:
            digest=walk(source,max_bytes,out.write);out.flush();os.fsync(out.fileno())
        if file_digest(target)!=digest:raise ValueError("restored bytes mismatch")
        os.link(target,dest)
    return digest
