"""Codec 16: independent packed numeric columns; no note-level repeat commands."""
import struct
from math import gcd
import ghx_columns as c

LIMIT=c.LIMIT
SUB=(0,1,2,3,7,9,12,13)
CHUNK=128
SHORT_ROWS = 4096
MASK=(1<<64)-1


def bits(values,width):
    acc=used=0
    out=bytearray()
    for v in values:
        acc |= v<<used
        used+=width
        while used>=8:
            out.append(acc&255);acc>>=8;used-=8
    if used:out.append(acc)
    return bytes(out)


def unbits(cursor,count,width):
    if not 0<=width<=64:raise ValueError("invalid bit width")
    data=cursor.take((count*width+7)//8)
    if width and width % 8 == 0:
        stride = width // 8
        for i in range(0, len(data), stride):
            yield int.from_bytes(data[i:i+stride], "little")
        return
    acc=used=p=0
    mask=(1<<width)-1
    for _ in range(count):
        while used<width:
            acc|=data[p]<<used;p+=1;used+=8
        yield acc&mask
        acc>>=width;used-=width
    if acc:raise ValueError("nonzero bit padding")


def patched_chunk(values):
    """One low-bit symbol per row, positive high parts at explicit positions."""
    if not 1<=len(values)<=128 or any(not 0<=v<=MASK for v in values):
        raise ValueError("invalid residual chunk")
    # tail[w] counts values that need more than w bits. Sum at
    # seven-bit intervals to obtain exact LEB128 high-part byte cost.
    hist=[0]*65
    for v in values:hist[v.bit_length()]+=1
    tail=[0]*65
    for w in range(63,-1,-1):tail[w]=tail[w+1]+hist[w+1]
    def cost(w):
        count=tail[w]
        gaps=count+int(count==1 and len(values)==128 and values[-1].bit_length()>w)
        return 1+(len(values)*w+7)//8+1+int(count>=128)+gaps+sum(tail[w:64:7])
    w=min(range(65),key=cost)
    out=bytearray((w,));out+=bits((v&((1<<w)-1) for v in values),w)
    c.put(out,tail[w]);previous=-1
    for i,v in enumerate(values):
        high=v>>w
        if high:
            c.put(out,i-previous);c.put(out,high);previous=i
    return bytes(out)

def unpatch(cur,count,width):
    if width>64:raise ValueError("invalid patched width")
    values=list(unbits(cur,count,width))
    exceptions=cur.var()
    if exceptions>count or (width==64 and exceptions):raise ValueError("invalid exception count")
    previous=-1
    for _ in range(exceptions):
        gap=cur.var();high=cur.var();position=previous+gap
        if not gap or position>=count or not 0<high<=(MASK>>width):
            raise ValueError("invalid residual exception")
        values[position]|=high<<width;previous=position
    return values


def numeric_candidates(tokens,patched=False,*,field=0,aligned_time=None,single_block=False):
    parsed=[c.fixed_token(t) for t in tokens]
    if any(v is None for v in parsed):return
    scale=max(s for s,n in parsed)
    values=[n*10**(scale-s) for s,n in parsed]
    if any(abs(x)>10**18 for x in values):return
    scales=[s for s,n in parsed]
    def minimum(v):
        s=scale
        while s and v%10==0:v//=10;s-=1
        return s
    if all(s==minimum(v) for s,v in zip(scales,values)):
        style=0;extra=b""
    elif len(set(scales))==1:
        style=1;extra=bytes([scales[0]])
    else:
        style=2;extra=bits(scales,4)
    factor=0
    for v in values:factor=gcd(factor,abs(v))
    factor=factor or 1
    values=[v//factor for v in values]
    large = field and len(tokens) > SHORT_ROWS
    for order in range(4):
        if large and order != (1 if field == 1 else 3) and not (field == 3 and order == 0):
            continue
        prev=gap=0;res=[]
        for v in values:
            if order==3:r=(v&MASK)^(prev&MASK)
            else:r=c.signed(v-(0 if order==0 else prev if order==1 else prev+gap))
            res.append(r);gap=v-prev;prev=v
        # A fixed whole-byte stride exposes matches across chunk boundaries.
        # The absolute start can widen the first chunk independently.
        if aligned_time is not None and field == 1 and scale and order == 1:
            # A single, possibly partial chunk determines its own width.
            first_count = min(len(res), CHUNK)
            width = (max(res[CHUNK:] or res).bit_length() + 7) // 8
            first = max(width, (max(res[:CHUNK]).bit_length() + 7) // 8)
            aligned = bytearray([scale, style, order, 0])
            c.put(aligned, factor)
            aligned += extra
            chunks = (len(res) + CHUNK - 1) // CHUNK
            size = len(aligned) + chunks + first * first_count + (len(res) - first_count) * width
            if width >= 2 and size <= 1 << 20:
                # One large gap can pad almost every row. On short streams
                # keep a second layout only from the first narrower chunk.
                local = None
                # Preserving the first stride can expose matches across the
                # first boundary. Include the header and all chunk widths.
                full_size = size + (len(res) - first_count) * (first - width)
                uniform = aligned.copy() if single_block and first > width and full_size < 64 << 10 else None
                for i in range(0, len(res), CHUNK):
                    chunk = res[i:i+CHUNK]
                    stride = width if i else first
                    if size < 64 << 10:
                        narrow = max(1, (max(chunk).bit_length() + 7) // 8)
                        if local is None and narrow < stride:
                            local = aligned.copy()
                        if local is not None:
                            local.append(8 * narrow)
                            for x in chunk:
                                local.extend(x.to_bytes(narrow, "little"))
                    if uniform is not None:
                        uniform.append(8 * first)
                        for x in chunk:
                            uniform.extend(x.to_bytes(first, "little"))
                    aligned.append(8 * stride)
                    for x in chunk:
                        aligned.extend(x.to_bytes(stride, "little"))
                aligned_time.append(bytes(aligned))
                if local is not None:
                    aligned_time.append(bytes(local))
                if uniform is not None:
                    aligned_time.append(bytes(uniform))
        for method in range(4 if patched else 3):
            if field and (method == 1 or (method == 3 and (large or field != 1))):
                continue
            out=bytearray([scale,style,order,method]);c.put(out,factor);out+=extra
            for i in range(0,len(res),CHUNK):
                chunk=res[i:i+CHUNK]
                width=max(chunk).bit_length()
                if method==0:
                    out.append(width);out+=bits(chunk,width)
                elif method==1:
                    # Rice quotient is bounded; choose the smallest bit cost.
                    k=min(range(max(0,width-10),min(63,width)+1),key=lambda k:sum((v>>k)+1+k for v in chunk))
                    if max(chunk)>>k>127:break
                    out.append(k)
                    acc=used=0
                    for v in chunk:
                        q=v>>k
                        acc|=((1<<q)|((v&((1<<k)-1))<<(q+1)))<<used
                        used+=q+1+k
                        while used>=8:out.append(acc&255);acc>>=8;used-=8
                    if used:out.append(acc)
                elif method==3:
                    out+=patched_chunk(chunk)
                else:
                    width=(width+7)//8
                    out.append(width)
                    for b in range(width):out.extend((v>>(8*b))&255 for v in chunk)
                if len(out)>LIMIT:break
            else:
                yield bytes(out)
        # A packed 8-bit chunk has the same payload as a one-byte
        # plane. Its marker can reuse a more frequent residual symbol.
        if large and order != 3 and max(res[1:]) <= 255 and res.count(8) > res.count(1):
            out = bytearray([scale, style, order, 0])
            c.put(out, factor)
            out += extra
            for i in range(0, len(res), CHUNK):
                # The first absolute timestamp may require more bytes.
                width = 8 if i else 8 * max(1, (res[0].bit_length() + 7) // 8)
                out.append(width)
                chunk = res[i:i+CHUNK]
                out.extend(chunk if width == 8 else bits(chunk, width))
            if len(out) <= LIMIT:
                yield bytes(out)


def expand_numeric(data,count,patched=False):
    cur=c.Cursor(data)
    scale,style,order,method=cur.take(4)
    if scale>12 or style>2 or order>3 or method>(3 if patched else 2):raise ValueError("invalid binary column header")
    factor=cur.var()
    if not 1<=factor<=10**18:raise ValueError("invalid common factor")
    if style==1:
        s=cur.take(1)[0];scales=[s]*count
    elif style==2:scales=list(unbits(cur,count,4))
    else:scales=None
    out=bytearray();prev=gap=0
    for i in range(0,count,CHUNK):
        n=min(CHUNK,count-i);width=cur.take(1)[0]
        if method==0:res=unbits(cur,n,width)
        elif method==3:res=unpatch(cur,n,width)
        elif method==2:
            if width>8:raise ValueError("invalid plane width")
            planes=cur.take(width*n)
            res=(sum(planes[b*n+j]<<(8*b) for b in range(width)) for j in range(n))
        else:
            if width>63:raise ValueError("invalid Rice parameter")
            def rice():
                acc=used=0
                def bit():
                    nonlocal acc,used
                    if not used:acc=cur.take(1)[0];used=8
                    v=acc&1;acc>>=1;used-=1
                    return v
                for _ in range(n):
                    q=0
                    while not bit():
                        q+=1
                        if q>127:raise ValueError("Rice quotient exceeds limit")
                    v=(q<<width)+sum(bit()<<b for b in range(width))
                    if v>MASK:raise ValueError("Rice residual overflow")
                    yield v
                if acc:raise ValueError("nonzero Rice padding")
            res=rice()
        for j,r in enumerate(res):
            if order==3:
                v=(prev&MASK)^r
                if v>>63:v-=1<<64
            else:v=(0 if order==0 else prev if order==1 else prev+gap)+c.unsign(r)
            if abs(v)>10**18:raise ValueError("binary coefficient out of range")
            gap=v-prev;prev=v
            v*=factor
            if abs(v)>10**18:raise ValueError("scaled coefficient out of range")
            s=scale if scales is None else scales[i+j]
            if s>scale:raise ValueError("invalid original scale")
            if scales is None:
                while s and v%10==0:v//=10;s-=1
            else:
                v,rem=divmod(v,10**(scale-s))
                if rem:raise ValueError("inexact original scale")
            token=c.spelling(s,v)
            out.append(13);c.put_blob(out,token)
            if len(out)>LIMIT:raise ValueError("expanded column exceeds limit")
    if not cur.done():raise ValueError("trailing binary column")
    return bytes(out)


def encode(raw,filtered,choose,ieee_candidates=None,entropy_candidates=None,patched=False,*,quick=False,
           refine_time=None,refine_lane=None,aligned_time=None,single_block=False):
    count,*sizes=c.HEAD.unpack_from(filtered)
    tokens=[[] for _ in range(3)]
    p=0
    while p<len(raw):
        _,n=c.REC.unpack_from(raw,p);p+=8
        fields=raw[p+1:p+n-1].split(b",",3);p+=n
        for target,field in zip(tokens,fields[:3]):target.append(field)
    head=bytearray();c.put(head,count);body=bytearray();p=24
    for i,n in enumerate(sizes):
        data=filtered[p:p+n];p+=n
        codec,packed=choose(data)
        best=(0,codec,data,packed)
        if 1<=i<=3:
            # Try all transforms, but compress only the four shortest plus
            # the best byte-plane candidate; retain original column fallback.
            candidates=sorted(numeric_candidates(tokens[i-1],patched,field=i if quick else 0,
                                                  aligned_time=aligned_time,single_block=single_block),key=len)
            # In quick mode the candidate generator already limits the search.
            selected=candidates[:] if quick else candidates[:4]
            plane=next((x for x in candidates if x[3]==2),None)
            if plane is not None and plane not in selected:selected.append(plane)
            extra=next((x for x in candidates if x[3]==3),None)
            if extra is not None and extra not in selected:selected.append(extra)
            for candidate in selected:
                sub,stored=choose(candidate)
                if len(stored)<len(best[3]):best=(1,sub,candidate,stored)
            if ieee_candidates is not None:
                ieee=sorted(ieee_candidates(tokens[i-1]),key=len)
                selected=ieee[:4]
                plane=next((x for x in ieee if x[2]==1),None)
                if plane is not None and plane not in selected:selected.append(plane)
                extra=next((x for x in ieee if x[2]==4),None)
                if extra is not None and extra not in selected:selected.append(extra)
                for candidate in selected:
                    sub,stored=choose(candidate)
                    if len(stored)<len(best[3]):best=(2,sub,candidate,stored)
            if entropy_candidates is not None:
                for candidate in entropy_candidates(tokens[i-1]):
                    if len(candidate)<len(best[3]):best=(3,0,candidate,candidate)
        mode,codec,data,packed=best
        if i==1 and refine_time is not None:
            codec,packed=refine_time(data,codec,packed)
        if i == 1 and aligned_time:
            # Short charts can also start with an ordinary time column.
            # The aligned candidate comes from the original decimal tokens.
            if count <= SHORT_ROWS:
                eligible = codec in (1, 7, 21) and len(packed) >= 128
            else:
                small_stream = single_block and len(aligned_time[0]) < 64 << 10
                eligible = (mode == 1 or small_stream) and codec in (7, 21) and len(packed) >= 1024
            if not eligible:
                aligned_time.clear()
        if i==2 and refine_lane is not None:
            codec,packed=refine_lane(data,codec,packed)
        head.extend((mode,codec));c.put(head,len(data));c.put(head,len(packed))
        body.extend(packed)
    return bytes(head+body)


def compact_directory(data, *, time_packet=None):
    """Reframe a binary directory, optionally replacing just the timestamp stream."""
    cur=c.Cursor(data);head=bytearray();count=cur.var();c.put(head,count)
    for i in range(5):
        mode,codec=cur.take(2);n=cur.var();stored=cur.var()
        if mode>3 or codec>31 or not 0<stored<=n<=LIMIT:
            raise ValueError("invalid source directory")
        if i == 0:
            sections = stored
        if i == 1 and time_packet is not None:
            old_size = stored
            codec, n, packet = time_packet
            mode, stored = 1, len(packet)
            if codec not in (7, 21) or not 0 < stored < n <= LIMIT:
                raise ValueError("invalid replacement timestamp extent")
        same=n==stored
        head.append(mode<<5|codec|(128 if same else 0))
        if i<4:c.put(head,stored)
        if not same:c.put(head,n)
    if time_packet is not None:
        head.extend(cur.take(sections))
        cur.take(old_size)
        head.extend(packet)
    return bytes(head)+cur.take(len(data)-cur.pos)


def preset_directory(data,unpack,choose):
    """Retain transforms; compare replacing ordinary byte streams by presets."""
    cur=c.Cursor(data);count=cur.var();entries=[]
    for _ in range(5):
        mode,codec=cur.take(2);n=cur.var();stored=cur.var()
        if mode>3 or codec>31 or not 0<stored<=n<=LIMIT:raise ValueError("invalid directory")
        entries.append((mode,codec,n,stored))
    head=bytearray();c.put(head,count);body=bytearray()
    for mode,codec,n,stored in entries:
        payload=cur.take(stored)
        if codec in SUB and stored>5 and n<=262144:
            candidate=choose(unpack(codec,payload,n),stored)
            if candidate is not None:codec,payload=26,candidate
        head.extend((mode,codec));c.put(head,n);c.put(head,len(payload));body+=payload
    if not cur.done():raise ValueError("trailing directory data")
    return compact_directory(bytes(head+body))


def decode(data,expected,unpack,expand_ieee=None,expand_entropy=None,context_decode=None,lzma_decode=None,patched=False,compact_header=False,preset_decode=None):
    cur=c.Cursor(data);count=cur.var()
    if not 0<count<=expected//8:raise ValueError("invalid binary row count")
    entries=[]
    for i in range(5):
        if compact_header:
            flag=cur.take(1)[0];mode=(flag>>5)&3;codec=flag&31;same=bool(flag&128)
            stored=cur.var() if i<4 else len(data)-cur.pos-sum(e[3] for e in entries)
            if not same:
                n=cur.var()
                if i==4:stored=len(data)-cur.pos-sum(e[3] for e in entries)
                if n==stored:raise ValueError("noncanonical compact length")
            else:n=stored
        else:mode,codec=cur.take(2);n=cur.var();stored=cur.var()
        if mode not in ((0,1,2,3) if expand_entropy is not None else (0,1,2) if expand_ieee is not None else (0,1)) or (mode and i not in (1,2,3)) or (codec not in SUB and not (codec==20 and context_decode is not None) and not (codec==21 and lzma_decode is not None) and not (codec==26 and preset_decode is not None)) or not 0<stored<=n<=LIMIT or (compact_header and codec==0 and n!=stored):
            raise ValueError("invalid binary entry")
        entries.append((mode,codec,n,stored))
    columns=[]
    for mode,codec,n,stored in entries:
        payload=cur.take(stored)
        col=context_decode(payload,n) if codec==20 else lzma_decode(payload,n) if codec==21 else preset_decode(payload,n) if codec==26 else unpack(codec,payload,n)
        columns.append(expand_entropy(col,count,unpack) if mode==3 else expand_ieee(col,count) if mode==2 else expand_numeric(col,count,patched) if mode else col)
        if 24+sum(map(len,columns))>LIMIT:raise ValueError("expanded columns exceed limit")
    if not cur.done():raise ValueError("trailing binary payload")
    return c.restore(c.HEAD.pack(count,*map(len,columns))+b"".join(columns),expected)
