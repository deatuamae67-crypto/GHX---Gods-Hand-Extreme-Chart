"""Codec 18 numeric mode 3: global residual byte planes with independent entropy models."""
import zlib
import ghx_columns as c
import ghx_rans
import ghx_mixed
import ghx_ieee as ieee
from ghx_binary import bits, unbits

MASK=(1<<64)-1
SUB=(0,1,7,9,12)

def fold(x):
    return ((x<<1)&MASK) ^ (MASK if x>>63 else 0)

def unfold(x):
    return ((x>>1) ^ (MASK if x&1 else 0))

def residuals(values,predictor):
    last=gap=0
    for v in values:
        if predictor==0:r=v
        elif predictor==1:r=v^last
        elif predictor in (2,4):r=(v-last)&MASK
        else:r=(v-last-gap)&MASK
        yield fold(r) if predictor>=4 else r
        gap=(v-last)&MASK;last=v

def encode_plane(data,zstd=None,context_encoder=None,lzma_encoder=None):
    # The symbols are bytes. Bit packing is a separate reversible option.
    width=max(data).bit_length()
    if not width:return b"\0"
    best=None
    for w in sorted({width,8}):
        raw=bits(data,w) if w<8 else data
        candidates=[(0,raw),(1,zlib.compress(raw,9)),(9,ghx_rans.encode(raw))]
        if len(raw)>=512:
            candidates.append((12,ghx_mixed.context_encode(raw)))
        if zstd is not None:
            packed=zstd.ZstdCompressor(level=9,write_content_size=True,write_checksum=True).compress(raw)
            if zstd.get_frame_parameters(packed).window_size<=c.LIMIT:candidates.append((7,packed))
        if context_encoder is not None and 32<=len(raw)<=4096:
            candidates.append((20,context_encoder(raw)))
        if lzma_encoder is not None and len(raw)>=32:
            candidates.append((21,lzma_encoder(raw)))
        for codec,packed in candidates:
            entry=bytearray((w,codec));c.put(entry,len(packed));entry.extend(packed)
            if best is None or len(entry)<len(best):best=entry
    return bytes(best)

def candidates(tokens,zstd=None,context_encoder=None,lzma_encoder=None):
    parsed=ieee.words(tokens)
    if parsed is None:return
    style,values=parsed
    # Search all six predictors; each byte plane has its own distribution.
    for predictor in range(6):
        res=list(residuals(values,predictor))
        combined=0
        for r in res:combined|=r
        shift=(combined&-combined).bit_length()-1 if combined else 0
        nplanes=((combined>>shift).bit_length()+7)//8
        out=bytearray((style,predictor,shift,nplanes))
        for p in range(nplanes):
            plane=bytes((r>>(shift+8*p))&255 for r in res)
            out+=encode_plane(plane,zstd,context_encoder,lzma_encoder)
        if len(out)<=c.LIMIT:yield bytes(out)

def expand(data,count,unpack,context_decoder=None,lzma_decoder=None):
    cur=c.Cursor(data)
    style,predictor,shift,nplanes=cur.take(4)
    if style>1 or predictor>5 or shift>63 or nplanes>8 or nplanes>(64-shift+7)//8:
        raise ValueError("invalid entropy header")
    residual=[0]*count
    for p in range(nplanes):
        w=cur.take(1)[0]
        if w==0:continue
        if w>8:raise ValueError("invalid entropy plane width")
        codec=cur.take(1)[0];stored=cur.var();size=(count*w+7)//8
        if (codec not in SUB and not (codec==20 and context_decoder is not None) and not (codec==21 and lzma_decoder is not None)) or not 0<stored<=size<=c.LIMIT:raise ValueError("invalid entropy plane")
        payload=cur.take(stored)
        raw=context_decoder(payload,size) if codec==20 else lzma_decoder(payload,size) if codec==21 else unpack(codec,payload,size)
        for i,b in enumerate(unbits(c.Cursor(raw),count,w)):
            x=b<<(shift+8*p)
            if x>MASK:raise ValueError("entropy residual overflow")
            residual[i]|=x
    if not cur.done():raise ValueError("trailing entropy column")
    out=bytearray();last=gap=0
    for r in residual:
        if predictor>=4:r=unfold(r)
        if predictor==0:v=r
        elif predictor==1:v=r^last
        elif predictor in (2,4):v=(last+r)&MASK
        else:v=(last+gap+r)&MASK
        gap=(v-last)&MASK;last=v
        out.append(13);c.put_blob(out,ieee.render(v,style))
        if len(out)>c.LIMIT:raise ValueError("expanded entropy column exceeds limit")
    return bytes(out)
