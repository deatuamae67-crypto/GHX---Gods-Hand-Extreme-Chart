"""Independent GHX1 structural validator; does not import the reference codec."""
import argparse
import bz2
from decimal import Decimal
import hashlib
import json
import lzma
import os
import struct
import zlib
from ghx_limits import manifest_budget

# Frozen GHXD v1 preset. ASCII, concatenated with no separators or NUL.
MANIFEST_DICTIONARY = (
    b'{"chart":{"song":{"song":"","bpm":120,"speed":1,'
    b'"player1":"","player2":"","gfVersion":"","stage":"","needsVoices":true,'
    b'"notes":[{"sectionNotes":[],"mustHitSection":false,"gfSection":false,"altAnim":false,'
    b'"changeBPM":false,"bpm":120,"sectionBeats":4,"lengthInSteps":16,"typeOfSection":0}],'
    b'"events":[]}},"blocks":[8],"notes":0,"temporal":[["0","0","0"]]}'
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_exact(f, n):
    data = f.read(n)
    require(len(data) == n, "unexpected EOF")
    return data


def pairs(items):
    result = {}
    for key, value in items:
        require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def invalid_constant(value):
    raise ValueError("nonfinite JSON value: " + value)


def load_json(data):
    return json.loads(data.decode("utf-8"), parse_float=Decimal,
                      object_pairs_hook=pairs, parse_constant=invalid_constant)


def inverse_columns(data, expected, cross=None, extended=False):
    require(24 <= len(data) <= 8 * 1024**2, "bad filtered size")
    count, *lengths = struct.unpack_from("<6I", data)
    require(0 < count <= expected // 8 and count <= min(lengths)
            and sum(lengths) == len(data) - 24, "bad column framing")
    streams, pos = [], 24
    for length in lengths:
        streams.append(iter(data[pos:pos+length]))
        pos += length

    def byte(stream):
        result = next(stream, None)
        require(result is not None, "truncated column")
        return result

    def var(stream):
        result = 0
        for i in range(10):
            b = byte(stream)
            require(i < 9 or b <= 1, "oversized varint")
            result += (b % 128) * 128**i
            if b < 128:
                require(i == 0 or b != 0, "noncanonical varint")
                return result
        raise ValueError("unterminated varint")

    def signed(stream):
        x = var(stream)
        return x // 2 if x % 2 == 0 else -(x // 2) - 1

    def blob(stream):
        length = var(stream)
        require(length <= 1024**2, "oversized field")
        return bytes(byte(stream) for _ in range(length))

    states = [{}, {}, {}]

    conditioned = [[{} for _ in range(256 if extended else 16)] for _ in range(2)]

    def numeric(index, context=0):
        stream = streams[index+1]
        scale = byte(stream)
        if scale == 13:
            return blob(stream)
        require(scale <= 12, "invalid numeric tag")
        state = states[index] if cross is None or index==1 else conditioned[index//2][context]
        previous, gap = state.get(scale, (0, 0))
        order=(2,1,0)[index] if cross is None else (1+(cross&1),1,(cross>>1)&1)[index]
        prediction = (0,previous,previous+gap)[order]
        coefficient = prediction + signed(stream)
        require(abs(coefficient) <= 10**18, "numeric coefficient exceeds limit")
        state[scale] = (coefficient, coefficient-previous)
        whole, frac = divmod(abs(coefficient), 10**scale)
        text = str(whole)
        if scale:
            text += "." + str(frac).rjust(scale, "0")
        if coefficient < 0:
            text = "-" + text
        return text.encode("ascii")

    result = bytearray()
    section = 0
    prior=0
    for _ in range(count):
        section += signed(streams[0])
        require(0 <= section < 2**32, "section out of bounds")
        tail=blob(streams[4])
        if cross is None:
            fields = [numeric(i) for i in range(3)]
        else:
            lane=numeric(1);context=0
            for b in lane:context=(31*context+b)%16
            next_prior=context
            if extended:
                sequence=lane+(bytes([255])+tail if cross&4 else b"")+(bytes([prior]) if cross&8 else b"")
                h=2166136261
                for b in sequence:h=((h^b)*16777619)%2**32
                h=h^(h//2**16);h=(h*0x85ebca6b)%2**32
                h=h^(h//2**13)
                context=(h^(h//256)^(h//2**24))%256
            prior=next_prior
            fields=[numeric(0,context),lane,numeric(2,context)]
        require(not tail or tail[0] == 44, "invalid extra fields")
        payload = b"[" + b",".join(fields) + tail + b"]"
        require(len(payload) <= 1024**2 and len(result) + 8 + len(payload) <= expected,
                "restored output exceeds declaration")
        result.extend(struct.pack("<II", section, len(payload)))
        result.extend(payload)
    require(len(result) == expected and all(next(x, None) is None for x in streams),
            "column count or output size mismatch")
    return bytes(result)


def inverse_rans(data, n):
    require(0 < n <= 8 * 1024**2 and len(data) >= 9, "bad rANS size")
    alphabet = int.from_bytes(data[:2], "little")
    require(1 <= alphabet <= 256 and len(data) >= 6+3*alphabet, "bad rANS table")
    symbols, freq, starts = [], {}, {}
    previous = -1
    for i in range(alphabet):
        p = 2+3*i
        sym = data[p]
        f = int.from_bytes(data[p+1:p+3], "little")
        require(sym > previous and 0 < f <= 4096 and len(symbols)+f <= 4096,
                "bad rANS frequency")
        previous = sym
        starts[sym], freq[sym] = len(symbols), f
        symbols += [sym]*f
    require(len(symbols) == 4096, "bad rANS table sum")
    pos = 2+3*alphabet
    state = int.from_bytes(data[pos:pos+4], "little")
    pos += 4
    require(2**23 <= state < 2**31, "bad rANS state")
    out = bytearray(n)
    for i in range(n):
        q, r = divmod(state, 4096)
        sym = symbols[r]
        out[i] = sym
        state = q*freq[sym]+r-starts[sym]
        while state < 2**23:
            require(pos < len(data), "truncated rANS")
            state = state*256+data[pos]
            pos += 1
    require(state == 2**23 and pos == len(data), "bad rANS terminal state")
    return bytes(out)


def inverse_zstd(data, n):
    try:
        import zstandard as zstd
    except ImportError as exc:
        raise ValueError("Zstandard codec requires pip install -r requirements-codecs.txt") from exc
    try:
        require(data[:4] == b"\x28\xb5\x2f\xfd", "invalid Zstandard frame magic")
        params = zstd.get_frame_parameters(data)
        require(params.content_size == n and params.window_size <= 8*1024**2
                and params.dict_id == 0, "invalid Zstandard frame parameters")
        result = zstd.ZstdDecompressor().decompress(data, max_output_size=n,
                                                    allow_extra_data=False)
    except zstd.ZstdError as exc:
        raise ValueError("invalid Zstandard stream") from exc
    require(len(result) == n, "wrong Zstandard output size")
    return result


def inverse_context(data, n):
    require(0 < n <= 8*1024**2 and len(data) >= 153, "bad context framing")
    entries = [struct.unpack_from("<BII", data, 9*i) for i in range(17)]
    require(sum(e[1] for e in entries) == n and entries[16][1] == 1
            and 153+sum(e[2] for e in entries) == len(data), "bad context sizes")
    streams, pos = [], 153
    for codec, size, stored in entries:
        require(codec in (0, 1) and stored <= size and
                (codec != 0 or stored == size), "bad context entry")
        payload = data[pos:pos+stored]
        pos += stored
        streams.append(iter(payload if codec == 0 else inverse_rans(payload, size)))
    context = 16
    result = bytearray(n)
    for i in range(n):
        b = next(streams[context], None)
        require(b is not None, "context exhausted")
        result[i] = b
        context = b//16
    require(all(next(s, None) is None for s in streams), "unused context bytes")
    return bytes(result)


def inverse_dictionary(data, count, n):
    require(0 < count <= n <= 8*1024**2, "bad dictionary bounds")
    pos = 0

    def var():
        nonlocal pos
        value = 0
        for i in range(10):
            require(pos < len(data), "short dictionary varint")
            b = data[pos]
            pos += 1
            require(i < 9 or b <= 1, "oversized varint")
            value += (b & 127) << (7*i)
            if b < 128:
                require(i == 0 or b != 0, "noncanonical varint")
                return value
        raise ValueError("unterminated varint")

    def blob():
        nonlocal pos
        size = var()
        require(size <= 1024**2 and pos+size <= len(data), "bad suffix size")
        result = data[pos:pos+size]
        pos += size
        return result

    def put_length(result, length):
        while length >= 128:
            result.append(128+(length % 128))
            length //= 128
        result.append(length)

    k = var()
    require(1 <= k <= 256, "bad dictionary size")
    entries = []
    total = 0
    for _ in range(k):
        tail = blob()
        total += len(tail)
        require(tail[:1] == b"," and total <= 65536 and tail not in entries, "bad suffix entry")
        entries.append(tail)
    out = bytearray()
    for _ in range(count):
        symbol = var()
        require(symbol <= k, "bad suffix ID")
        tail = entries[symbol-1] if symbol else blob()
        require(not tail or tail[0] == 44, "bad literal suffix")
        token = bytearray()
        put_length(token, len(tail))
        require(len(out)+len(token)+len(tail) <= n, "suffix output exceeds limit")
        out.extend(token)
        out.extend(tail)
    require(pos == len(data) and len(out) == n, "suffix count or size mismatch")
    return bytes(out)


def inverse_mixed(data, n):
    require(0 < n <= 8*1024**2 and len(data) >= 69, "bad mixed header")
    rows = int.from_bytes(data[:4], "little")
    entries = [struct.unpack_from("<BIII", data, 4+13*i) for i in range(5)]
    require(0 < rows <= n//8 and 24+sum(e[1] for e in entries) <= 8*1024**2
            and 69+sum(e[3] for e in entries) == len(data), "bad mixed sizes")
    columns, pos = [], 69
    for i, (flags, raw, intermediate, stored) in enumerate(entries):
        codec, dictionary = flags & 127, bool(flags & 128)
        require(codec in (0, 1, 2, 3, 7, 9, 12, 13) and rows <= raw <= 8*1024**2
                and 0 < stored <= intermediate <= 8*1024**2
                and (not dictionary or i == 4) and (dictionary or raw == intermediate),
                "bad mixed entry")
        payload = decode(codec, data[pos:pos+stored], intermediate)
        pos += stored
        columns.append(inverse_dictionary(payload, rows, raw) if dictionary else payload)
    return inverse_columns(struct.pack("<6I", rows, *(len(c) for c in columns)) +
                           b"".join(columns), n)


def inverse_arithmetic(data, size):
    """Independent inverse of the mixed adaptive binary range stream."""
    from array import array
    require(0 < size <= 8*1024**2 and len(data) >= 5 and data[0] == 0,
            "invalid arithmetic framing")
    probabilities = [array("H", [2048])*n for n in (256, 65536, 65536, 65536)]
    seen = [bytearray(n) for n in (256, 65536, 65536, 65536)]
    code = int.from_bytes(data[1:5], "big")
    width, pos, history = 0xffffffff, 5, 0
    require(code < width, "invalid initial arithmetic state")
    result = bytearray(size)
    for i in range(size):
        prefix = 1
        for _ in range(8):
            keys = [prefix, (history % 256)*256+prefix,
                    ((history % 65536)*257 ^ prefix*251) % 65536,
                    ((history % 65536)*40503 ^ (history//65536)*509 ^ prefix*257) % 65536]
            numerator = denominator = 0
            for table, key in enumerate(keys):
                w = 1+seen[table][key]
                numerator += w*probabilities[table][key]
                denominator += w
            p = min(4095, max(1, numerator//denominator))
            cut = (width//4096)*p
            if code < cut:
                digit = 0
                width = cut
            else:
                digit = 1
                code -= cut
                width -= cut
            while width < 16777216:
                require(pos < len(data), "truncated arithmetic data")
                width *= 256
                code = code*256+data[pos]
                pos += 1
            require(code < width, "invalid arithmetic interval")
            for table, key in enumerate(keys):
                old = probabilities[table][key]
                target = 1 if digit else 4095
                if old < target:
                    new = old+(target-old+31)//32
                elif old > target:
                    new = old-(old-target+31)//32
                else:
                    new = old
                probabilities[table][key] = new
                seen[table][key] = min(15, seen[table][key]+1)
            prefix = prefix*2+digit
        value = prefix-256
        result[i] = value
        history = (history*256+value) % 16777216
    require(pos == len(data) and code == 0, "bad arithmetic termination")
    return bytes(result)


def inverse_compact_columns(data, n):
    """Read the compact directory independently and use the column inverse."""
    require(0 < n <= 8*1024**2, "bad decoded size")
    cursor = 0

    def var():
        nonlocal cursor
        value = 0
        for j in range(4):
            require(cursor < len(data), "truncated compact integer")
            b = data[cursor]
            cursor += 1
            value += (b & 127) * 128**j
            if b < 128:
                require(j == 0 or b != 0, "noncanonical compact integer")
                require(value <= 8*1024**2, "compact integer exceeds limit")
                return value
        raise ValueError("compact integer too long")

    count = var()
    require(0 < count <= n//8, "bad row count")
    entries = []
    for i in range(5):
        require(cursor < len(data), "truncated compact flags")
        flags = data[cursor]
        cursor += 1
        raw = var()
        intermediate = var() if flags & 128 else raw
        stored = var()
        require((flags & 127) in (0,1,2,3,7,9,12,13)
                and (not flags & 128 or i == 4)
                and count <= raw and 0 < stored <= intermediate,
                "invalid compact entry")
        entries.append((flags, raw, intermediate, stored))
    require(cursor+sum(e[3] for e in entries) == len(data)
            and 24+sum(e[1] for e in entries) <= 8*1024**2, "bad compact sizes")
    expanded = struct.pack("<I", count) + b"".join(struct.pack("<BIII", *e) for e in entries)
    return inverse_mixed(expanded+data[cursor:], n)


def ieee_text(word,style):
    sign="-" if word>>63 else ""
    exponent=(word>>52)&2047
    coefficient=word%(2**52)
    require(exponent!=2047,"nonfinite IEEE word")
    if exponent:coefficient+=2**52
    power=(exponent or 1)-1075
    if not coefficient:return (sign+"0").encode()
    while power<0 and coefficient%2==0:
        coefficient//=2;power+=1
    if power>=0:return (sign+str(coefficient<<power)).encode()
    digits=str(coefficient*5**(-power))
    point=len(digits)+power
    if style==0 and point<=-6:
        return (sign+digits[0]+("."+digits[1:] if len(digits)>1 else "")+
                "E"+str(point-1)).encode()
    if point<=0:return (sign+"0."+"0"*(-point)+digits).encode()
    return (sign+digits[:point]+"."+digits[point:]).encode()


def inverse_entropy(data,rows,high=False,compact=False):
    """Independent plane inverse, using integer-only IEEE rendering."""
    pos=0
    mask=2**64-1
    def read(n):
        nonlocal pos
        require(0<=n<=len(data)-pos,"truncated entropy stream")
        out=data[pos:pos+n];pos+=n;return out
    def var():
        result=0
        for j in range(10):
            b=read(1)[0]
            require(j<9 or b<=1,"entropy varint overflow")
            result+=(b%128)*128**j
            if b<128:
                require(not j or b!=0,"noncanonical entropy varint")
                return result
        raise ValueError("unterminated entropy varint")
    style,predictor,shift,planes=read(4)
    require(style<=1 and predictor<=5 and shift<=63 and planes<=(71-shift)//8,
            "invalid entropy header")
    residual=[0]*rows
    for p in range(planes):
        w=read(1)[0]
        if w==0:continue
        require(w<=8,"invalid plane width")
        codec=read(1)[0];stored=var();n=(rows*w+7)//8
        require((codec in (0,1,7,9,12) or (high and codec==20) or (compact and codec==21)) and 0<stored<=n<=8*1024**2,"invalid plane framing")
        payload=read(stored)
        raw=inverse_high_context(payload,n) if codec==20 else inverse_raw_lzma(payload,n) if codec==21 else decode(codec,payload,n)
        acc=used=j=0
        for i in range(rows):
            while used<w:
                acc+=raw[j]<<used;j+=1;used+=8
            v=acc%(2**w);acc>>=w;used-=w
            v<<=shift+8*p
            require(v<=mask,"entropy residual overflow")
            residual[i]|=v
        require(not acc and j==len(raw),"invalid plane padding")
    require(pos==len(data),"trailing entropy data")
    previous=gap=0;out=bytearray()
    for r in residual:
        if predictor>=4:r=((r>>1)^ (mask if r&1 else 0))
        if predictor==0:word=r
        elif predictor==1:word=r^previous
        elif predictor in (2,4):word=(previous+r)&mask
        else:word=(previous+gap+r)&mask
        gap=(word-previous)&mask;previous=word
        token=ieee_text(word,style)
        out.append(13);n=len(token)
        while n>=128:out.append((n&127)|128);n>>=7
        out.append(n);out.extend(token)
        require(len(out)<=8*1024**2,"expanded entropy column exceeds limit")
    return bytes(out)


def inverse_patches(read,count,width):
    require(width<=64,"invalid patched width")
    low=int.from_bytes(read((count*width+7)//8),"little")
    values=[]
    for _ in range(count):
        values.append(low%(2**width));low>>=width
    require(low==0,"invalid patched padding")
    def var():
        result=0
        for i in range(10):
            b=read(1)[0]
            require(i<9 or b<=1,"oversized patch integer")
            result+=(b%128)*128**i
            if b<128:
                require(i==0 or b!=0,"noncanonical patch integer")
                return result
        raise ValueError("unterminated patch integer")
    n=var()
    require(n<=count and (width<64 or n==0),"invalid patch count")
    position=-1
    for _ in range(n):
        gap=var();high=var();position+=gap
        require(gap>0 and position<count and 0<high<2**(64-width),"invalid residual patch")
        values[position]+=high*2**width
    return values


def inverse_ieee(data, rows, patched=False):
    """Integer-only rendering of exact binary64 values, independent of encoder."""
    pos=0
    mask=2**64-1
    def read(n):
        nonlocal pos
        require(0<=n<=len(data)-pos,"truncated IEEE stream")
        out=data[pos:pos+n];pos+=n;return out
    def var():
        value=0
        for j in range(10):
            b=read(1)[0]
            require(j<9 or b<=1,"IEEE varint overflow")
            value+=(b%128)*128**j
            if b<128:
                require(not j or b!=0,"noncanonical IEEE varint")
                return value
        raise ValueError("unterminated IEEE varint")
    style,predictor,method=read(3)
    require(style<=1 and predictor<=3 and method<=(4 if patched else 3),"invalid IEEE header")
    out=bytearray();last=gap=0
    for base in range(0,rows,128):
        count=min(128,rows-base)
        m=read(1)[0] if method==3 else method
        if m==0:
            w=read(1)[0];require(w<=64,"invalid IEEE width")
            x=int.from_bytes(read((count*w+7)//8),"little")
            residual=[]
            for _ in range(count):
                residual.append(x%(2**w));x>>=w
            require(x==0,"nonzero IEEE padding")
        elif m==1:
            w=read(1)[0];require(w<=8,"invalid IEEE plane width")
            planes=read(w*count)
            residual=[int.from_bytes(planes[i::count],"little") for i in range(count)]
        elif m==2:residual=[var() for _ in range(count)]
        elif m==4 and method==4:residual=inverse_patches(read,count,read(1)[0])
        else:raise ValueError("invalid IEEE adaptive method")
        for r in residual:
            if predictor==0:word=r
            elif predictor==1:word=r^last
            elif predictor==2:word=(last+r)&mask
            else:word=(last+gap+r)&mask
            gap=(word-last)&mask;last=word
            token=ieee_text(word,style)
            out.append(13)
            length=len(token)
            while length>=128:
                out.append((length&127)|128);length>>=7
            out.append(length);out.extend(token)
            require(len(out)<=8*1024**2,"expanded IEEE column exceeds limit")
    require(pos==len(data),"trailing IEEE stream")
    return bytes(out)


def inverse_high_context(data,size):
    """Independent inverse of the order 0..5 context stream."""
    require(0<size<=8*1024**2 and len(data)>=5 and data[0]==0,"invalid context framing")
    tables=[bytearray(n*2) for n in (256,65536,65536,65536,65536,65536)]
    code=int.from_bytes(data[1:5],"big");width=2**32-1;pos=5
    require(code<width,"invalid initial context state")
    history=0;out=bytearray()
    for i in range(size):
        prefix=1
        for _ in range(8):
            keys=[prefix]
            if i:keys.append((history%256)*256+prefix)
            for order in range(2,min(5,i)+1):
                suffix=history%256**order
                keys.append(((suffix*0x9E3779B185EBCA87+prefix*0xC2B2AE3D27D4EB4F)%2**64)//2**48)
            probability=2048
            for table,key in zip(tables,keys):
                zero,one=table[2*key:2*key+2]
                probability=(probability*4+zero*4096)//(zero+one+4)
            cut=(width//4096)*max(1,min(4095,probability))
            digit=int(code>=cut)
            if digit:width-=cut;code-=cut
            else:width=cut
            while width<2**24:
                require(pos<len(data),"truncated context data")
                width*=256;code=code*256+data[pos];pos+=1
            require(code<width,"invalid context interval")
            for table,key in zip(tables,keys):
                at=key*2;zero,one=table[at:at+2]
                if zero+one>=64:zero=(zero+1)//2;one=(one+1)//2
                table[at]=zero+1-digit;table[at+1]=one+digit
            prefix=prefix*2+digit
        out.append(prefix-256);history=(history*256+prefix-256)%2**40
    require(pos==len(data) and code==0,"invalid context termination")
    return bytes(out)


def inverse_preset(data,n):
    require(0<n<=8*1024**2 and 5<=len(data)<=8*1024**2 and data[0]<8,"invalid preset bounds")
    model=data[0]
    def frequency(b):
        if model==6:return 1+3072*(b==0)+48*(b<16)
        return 1+(15,1920,960,240,60,120,0,40)[model]*(
            (True,b<2,b<4,b<16,b<64,b<16 or 128<=b<144,False,32<=b<128)[model])
    slots=[]
    for b in range(256):
        f=frequency(b);slots.extend([(b,f,len(slots))]*f)
    require(len(slots)==4096,"invalid preset table")
    state=int.from_bytes(data[1:5],"little");pos=5
    require(2**23<=state<2**31,"invalid preset state")
    out=bytearray()
    for _ in range(n):
        low=state%4096
        b,f,start=slots[low];out.append(b)
        state=f*(state//4096)+low-start
        while state<2**23:
            require(pos<len(data),"truncated preset data")
            state=state*256+data[pos];pos+=1
    require(pos==len(data) and state==2**23,"invalid preset termination")
    return bytes(out)


def inverse_binary(data, expected, ieee=False, entropy=False, high_context=False, compact=False, patched=False, compact_header=False, preset=False):
    """Independent inverse of codec 16, with explicit bounded row tokens."""
    limit=8*1024**2
    pos=0
    def take(n):
        nonlocal pos
        require(0<=n<=len(data)-pos,"truncated binary directory")
        b=data[pos:pos+n];pos+=n;return b
    def var():
        n=0
        for i in range(10):
            b=take(1)[0]
            require(i<9 or b<=1,"oversized binary integer")
            n+=(b%128)*128**i
            if b<128:
                require(not i or b!=0,"noncanonical binary integer")
                return n
        raise ValueError("unterminated binary integer")
    rows=var()
    require(0<rows<=expected//8 and expected<=limit,"invalid binary row count")
    entries=[]
    for i in range(5):
        if compact_header:
            descriptor=take(1)[0]
            mode,codec=(descriptor//32)%4,descriptor%32
            same=descriptor>=128
            stored=var() if i!=4 else None
            length=None if same else var()
            if i==4:stored=len(data)-pos-sum(e[3] for e in entries)
            if same:length=stored
            require(same or length!=stored,"noncanonical compact length")
            require(codec!=0 or length==stored,"invalid stored column length")
        else:mode,codec=take(2);length,stored=var(),var()
        require(mode in ((0,1,2,3) if entropy else (0,1,2) if ieee else (0,1)) and (not mode or 1<=i<=3) and
                (codec in (0,1,2,3,7,9,12,13) or (codec==20 and high_context) or (codec==21 and compact) or (codec==26 and preset)) and 0<stored<=length<=limit,
                "invalid binary directory")
        entries.append((mode,codec,length,stored))

    def numeric(stream):
        offset=0
        def read(n):
            nonlocal offset
            require(0<=n<=len(stream)-offset,"truncated binary numeric stream")
            b=stream[offset:offset+n];offset+=n;return b
        scale,style,order,method=read(4)
        require(scale<=12 and style<=2 and order<=3 and method<=(3 if patched else 2),"invalid numeric format")
        factor=0
        for i in range(10):
            b=read(1)[0]
            require(i<9 or b<=1,"oversized factor")
            factor+=(b%128)*128**i
            if b<128:
                require(not i or b!=0,"noncanonical factor")
                break
        else:raise ValueError("unterminated factor")
        require(1<=factor<=10**18,"invalid common factor")
        scales=None
        if style==1:scales=[read(1)[0]]*rows
        elif style==2:
            raw=read((rows+1)//2)
            scales=[(raw[i//2]>>(4*(i%2)))%16 for i in range(rows)]
            require(rows%2==0 or raw[-1]<16,"nonzero scale padding")
        out=bytearray();last=gap=0
        for base in range(0,rows,128):
            count=min(128,rows-base);w=read(1)[0]
            if method==0:
                require(w<=64,"invalid bit width")
                x=int.from_bytes(read((count*w+7)//8),"little")
                values=[]
                for _ in range(count):
                    values.append(x%2**w);x>>=w
                require(x==0,"nonzero bit padding")
            elif method==3:values=inverse_patches(read,count,w)
            elif method==2:
                require(w<=8,"invalid plane width")
                raw=read(w*count)
                values=[int.from_bytes(raw[i::count],"little") for i in range(count)]
            else:
                require(w<=63,"invalid Rice parameter")
                used=0;current=0
                def bit():
                    nonlocal used,current
                    if not used:current=read(1)[0];used=8
                    v=current%2;current//=2;used-=1
                    return v
                values=[]
                for _ in range(count):
                    q=0
                    while bit()==0:
                        q+=1;require(q<=127,"oversized Rice quotient")
                    v=q*2**w+sum(bit()*2**j for j in range(w))
                    require(v<2**64,"oversized Rice residual")
                    values.append(v)
                require(current==0,"nonzero Rice padding")
            for j,r in enumerate(values):
                if order==3:
                    v=(last%2**64)^r
                    if v>=2**63:v-=2**64
                else:
                    v=(0,last,last+gap)[order]+(r//2 if r%2==0 else -r//2)
                require(abs(v)<=10**18,"binary coefficient out of bounds")
                gap=v-last;last=v
                v*=factor
                require(abs(v)<=10**18,"scaled coefficient exceeds limit")
                s=scale if scales is None else scales[base+j]
                require(s<=scale,"invalid scale")
                if scales is None:
                    while s and v%10==0:v//=10;s-=1
                else:
                    v,rem=divmod(v,10**(scale-s));require(rem==0,"inexact scale")
                whole,frac=divmod(abs(v),10**s)
                token=("-" if v<0 else "")+str(whole)
                if s:token+="."+str(frac).zfill(s)
                b=token.encode("ascii")
                out.extend((13,len(b)));out.extend(b)
                require(len(out)<=limit,"expanded numeric column exceeds limit")
        require(offset==len(stream),"trailing binary numeric bytes")
        return bytes(out)
    columns=[]
    for mode,codec,n,stored in entries:
        payload=take(stored)
        column=inverse_high_context(payload,n) if codec==20 else inverse_raw_lzma(payload,n) if codec==21 else inverse_preset(payload,n) if codec==26 else decode(codec,payload,n)
        columns.append(inverse_entropy(column,rows,high_context,compact) if mode==3 else inverse_ieee(column,rows,patched) if mode==2 else numeric(column) if mode else column)
        require(24+sum(map(len,columns))<=limit,"expanded columns exceed limit")
    require(pos==len(data),"trailing binary directory data")
    return inverse_columns(struct.pack("<6I",rows,*map(len,columns))+b"".join(columns),expected)


def inverse_cross(data,expected,extended=False):
    pos=0
    def read(n):
        nonlocal pos
        require(0<=n<=len(data)-pos,"truncated cross-field data")
        out=data[pos:pos+n];pos+=n;return out
    def var():
        result=0
        for i in range(10):
            b=read(1)[0]
            require(i<9 or b<=1,"oversized cross-field varint")
            result+=(b%128)*128**i
            if b<128:
                require(not i or b!=0,"noncanonical cross-field varint")
                return result
        raise ValueError("unterminated cross-field varint")
    mode=read(1)[0];rows=var()
    require(mode<=(15 if extended else 3) and 0<rows<=expected//8 and expected<=8*1024**2,"invalid cross-field header")
    entries=[]
    for _ in range(5):
        codec=read(1)[0];n=var();stored=var()
        require(codec in (0,1,2,3,7,9,12,13) and 0<stored<=n<=8*1024**2 and rows<=n,
                "invalid cross-field entry")
        entries.append((codec,n,stored))
    require(24+sum(e[1] for e in entries)<=8*1024**2,"oversized cross-field columns")
    columns=[decode(codec,read(stored),n) for codec,n,stored in entries]
    require(pos==len(data),"trailing cross-field bytes")
    return inverse_columns(struct.pack("<6I",rows,*map(len,columns))+b"".join(columns),expected,mode,extended)


def inverse_raw_lzma(data,n):
    require(0<n<=8*1024**2 and 0<len(data)<=8*1024**2,"invalid raw LZMA2 bounds")
    d=4096
    while d<n:d*=2
    try:
        stream=lzma.LZMADecompressor(format=lzma.FORMAT_RAW,
                    filters=[dict(id=lzma.FILTER_LZMA2,dict_size=d)])
        decoded=stream.decompress(data,max_length=n+1)
    except lzma.LZMAError as error:
        raise ValueError("invalid raw LZMA2 data") from error
    require(len(decoded)==n and stream.eof and not stream.unused_data,"invalid raw LZMA2 termination")
    return decoded


def inverse_predictor(data,expected):
    require(0<expected<=8*1024**2 and 0<len(data)<=8*1024**2,"invalid predictor size")
    def byte(it):
        x=next(it,None);require(x is not None,"truncated predictor byte");return x
    def var(it):
        u=0
        for i in range(10):
            b=byte(it);require(i<9 or b<=1,"predictor varint overflow")
            u+=(b%128)*128**i
            if b<128:
                require(not i or b!=0,"noncanonical predictor integer");return u
        raise ValueError("unterminated predictor integer")
    def signed(it):
        u=var(it);return u//2 if u%2==0 else -(u//2)-1
    def blob(it):
        n=var(it);require(n<=1024**2,"predictor literal too large")
        return bytes(byte(it) for _ in range(n))
    header=iter(data);rows=var(header);require(0<rows<=expected//8,"invalid predictor rows")
    entries=[]
    for _ in range(5):
        codec=byte(header);n=var(header);stored=var(header)
        require(codec in (0,1,2,3) and rows<=n<=8*1024**2 and 0<stored<=n,"invalid predictor directory")
        entries.append((codec,n,stored))
    require(sum(e[1] for e in entries)<=8*1024**2,"predictor columns too large")
    streams=[iter(decode(codec,bytes(byte(header) for _ in range(stored)),n)) for codec,n,stored in entries]
    require(next(header,None) is None,"trailing predictor data")
    modes=[byte(streams[i]) for i in (1,2,3)]
    require(all(m<=11 for m in modes) and modes[1] in (0,1,2,3,4,10),"invalid predictor modes")
    states=[{},{},{}];orders=[0,0,0]
    def numeric(index,i,lane=b""):
        mode=modes[index];it=streams[index+1]
        if i%128==0:
            orders[index]=byte(it) if mode>=10 else mode%5
            require(orders[index]<=4,"invalid predictor order")
        scale=byte(it)
        if scale==13:return blob(it)
        require(scale<=12,"invalid predictor scale")
        h=0
        if 5<=mode<=9 or mode==11:
            for b in lane:h=(31*h+b)%16
        hist=states[index].setdefault((h,scale),[])
        diff=list(reversed(hist));p=0
        for _ in range(min(orders[index],len(diff))):
            p+=diff[0];diff=[a-b for a,b in zip(diff,diff[1:])]
        n=p+signed(it);require(abs(n)<=10**18,"predictor coefficient overflow")
        hist.append(n)
        if len(hist)>4:hist.pop(0)
        whole,frac=divmod(abs(n),10**scale)
        text=("-" if n<0 else "")+str(whole)
        if scale:text+="."+str(frac).rjust(scale,"0")
        return text.encode("ascii")
    out=bytearray();section=0
    for i in range(rows):
        section+=signed(streams[0]);require(0<=section<2**32,"invalid section")
        lane=numeric(1,i);time=numeric(0,i,lane);sustain=numeric(2,i,lane);tail=blob(streams[4])
        require(not tail or tail[0]==44,"invalid suffix")
        n=4+len(time)+len(lane)+len(sustain)+len(tail)
        require(n<=1024**2 and len(out)+8+n<=expected,"predictor output exceeds bound")
        out+=struct.pack("<II",section,n)+b"["+time+b","+lane+b","+sustain+tail+b"]"
    require(len(out)==expected and all(next(it,None) is None for it in streams),"predictor extent mismatch")
    return bytes(out)


def decode(codec, data, n):
    require(type(n) is int and 0<n<=8*1024**2 and 0<len(data)<=8*1024**2,"invalid block extent")
    if codec==40:
        from validate_binary_entropy import decode as inverse_entropy
        return inverse_entropy(data,n)
    if codec==35:
        from validate_record_dictionary import decode as inverse_dictionary
        return inverse_dictionary(data,n)
    if codec==30:return inverse_predictor(data,n)
    if codec==21:
        require(bool(data),"missing raw LZMA2 mode")
        if data[0]==0:return inverse_raw_lzma(data[1:],n)
        require(data[0]==1 and len(data)>5,"invalid raw LZMA2 mode")
        size=int.from_bytes(data[1:5],"little")
        require(24<=size<=8*1024**2,"invalid filtered size")
        return inverse_columns(inverse_raw_lzma(data[5:],size),n)
    if codec==26:return inverse_binary(data,n,True,True,True,True,True,True,True)
    if codec==25:return inverse_cross(data,n,True)
    if codec==24:return inverse_binary(data,n,True,True,True,True,True,True)
    if codec==23:return inverse_binary(data,n,True,True,True,True,True)
    if codec==22:return inverse_binary(data,n,True,True,True,True)
    if codec == 20:
        return inverse_binary(data,n,True,True,True)
    if codec == 19:
        return inverse_cross(data,n)
    if codec == 18:
        return inverse_binary(data,n,True,True)
    if codec == 17:
        return inverse_binary(data,n,True)
    if codec == 16:
        return inverse_binary(data,n)
    if codec == 13:
        return inverse_arithmetic(data, n)
    if codec == 14:
        require(len(data) > 4, "truncated arithmetic columns")
        length = int.from_bytes(data[:4], "little")
        require(24 <= length <= 8*1024**2, "bad filtered size")
        return inverse_columns(inverse_arithmetic(data[4:], length), n)
    if codec == 15:
        return inverse_compact_columns(data, n)
    require(0 < n <= 8*1024**2, "bad decoded size")
    if codec == 11:
        return inverse_mixed(data, n)
    if codec == 12:
        return inverse_context(data, n)
    if codec in (8, 10):
        require(len(data) > 4, "truncated filtered payload")
        filtered_size = int.from_bytes(data[:4], "little")
        require(24 <= filtered_size <= 8*1024**2, "bad filtered size")
        return inverse_columns(decode(codec - 1, data[4:], filtered_size), n)
    if codec == 7:
        return inverse_zstd(data, n)
    if codec == 9:
        return inverse_rans(data, n)
    if codec in (4, 5, 6):
        require(len(data) > 4, "truncated filtered payload")
        filtered_size = struct.unpack_from("<I", data)[0]
        require(24 <= filtered_size <= 8 * 1024**2, "bad filtered size")
        return inverse_columns(decode(codec - 3, data[4:], filtered_size), n)
    if codec == 0:
        result = data
    elif codec == 1:
        stream = zlib.decompressobj()
        result = stream.decompress(data, n + 1)
        require(stream.eof and not stream.unused_data and not stream.unconsumed_tail,
                "invalid zlib stream")
    elif codec in (2, 3):
        stream = (bz2.BZ2Decompressor() if codec == 2 else
                  lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=128 * 1024**2))
        result = stream.decompress(data, max_length=n + 1)
        require(stream.eof and not stream.unused_data, "invalid compressed stream")
    else:
        raise ValueError("unknown codec")
    require(len(result) == n, "wrong decoded size")
    return result


def temporal_number(text):
    import re
    require(type(text) is str and len(text)<=1024**2 and
            re.fullmatch(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?",text),
            "invalid temporal number")
    exponent=re.split("[eE]",text)
    require(len(exponent)==1 or abs(int(exponent[1]))<=10**9,"temporal exponent exceeds limit")
    return Decimal(text)


def temporal_end(note):
    from decimal import localcontext, MAX_EMAX, MIN_EMIN
    a,b=(temporal_number(str(note[i])) for i in (0,2))
    if b<=0:
        return a
    if a==0:
        return b

    def lowest_nonzero(x):
        _, digits, exp=x.as_tuple()
        for d in reversed(digits):
            if d:
                return exp
            exp+=1
        return exp

    width=max(a.adjusted(),b.adjusted())-min(lowest_nonzero(a),lowest_nonzero(b))+1
    require(width<=4096,"sustain endpoint exceeds exact arithmetic span")
    with localcontext() as ctx:
        # Strip insignificant trailing zeroes without rounding.
        ctx.prec=max(width+1,len(a.as_tuple().digits),len(b.as_tuple().digits))
        ctx.Emax,ctx.Emin=MAX_EMAX,MIN_EMIN
        a,b=a.normalize(),b.normalize()
        ctx.prec=width+1
        return a+b


def validate(path, max_notes=10_000_000, *, reuse_decoded_blocks=True):
    require(type(max_notes) is int and 0 <= max_notes < 2**64, "invalid note budget")
    with open(path, "rb") as f:
        magic, revision = struct.unpack("<4sI", read_exact(f, 8))
        require(magic == b"GHX1" and revision in (1,2), "unsupported header")
        size = f.seek(0, os.SEEK_END)
        require(size >= 60, "truncated archive")
        f.seek(size - 52)
        tag, offset, length, checksum = struct.unpack("<4sQQ32s", read_exact(f, 52))
        require(tag in (b"GHXE",b"GHXZ",b"GHXD") and 8 <= offset and 0 < length <= manifest_budget()
                and offset + length + 52 == size, "bad footer")
        f.seek(offset)
        metadata = read_exact(f, length)
        require(hashlib.sha256(metadata).digest() == checksum, "manifest hash mismatch")
        if tag in (b"GHXZ",b"GHXD"):
            require(len(metadata)>4,"truncated compressed manifest")
            expanded=int.from_bytes(metadata[:4],"little")
            require(0<expanded<=manifest_budget(),"invalid expanded manifest size")
            preset = tag == b"GHXD"
            require(len(metadata) >= 6 and bool(metadata[5] & 0x20) == preset,
                    "invalid manifest dictionary flag")
            if preset:
                require(len(metadata) >= 10 and int.from_bytes(metadata[6:10],"big") ==
                        zlib.adler32(MANIFEST_DICTIONARY),"invalid manifest dictionary ID")
            stream = zlib.decompressobj(zdict=MANIFEST_DICTIONARY) if preset else zlib.decompressobj()
            try:
                metadata=stream.decompress(metadata[4:],expanded+1)
            except zlib.error as exc:
                raise ValueError("invalid manifest zlib stream") from exc
            require(len(metadata)==expanded and stream.eof and
                    not stream.unused_data and not stream.unconsumed_tail,"invalid compressed manifest")
        manifest = load_json(metadata)
        keys={"chart","notes","blocks"} | ({"temporal"} if revision==2 else set())
        require(isinstance(manifest, dict) and set(manifest) == keys,
                "bad manifest")
        chart = manifest["chart"]
        require(isinstance(chart, dict) and isinstance(chart.get("song"), dict),
                "bad chart skeleton")
        sections = chart["song"].get("notes")
        require(isinstance(sections, list), "bad sections")
        require(all(isinstance(x, dict) and ("sectionNotes" not in x or x["sectionNotes"] == [])
                    for x in sections), "bad section skeleton")
        expected, index = manifest["notes"], manifest["blocks"]
        require(type(expected) is int and 0 <= expected <= max_notes, "note budget exceeded")
        require(isinstance(index, list), "bad index")
        temporal=None
        if revision==2:
            entries=manifest["temporal"]
            require(isinstance(entries,list) and len(entries)==len(index),"invalid temporal index length")
            temporal=[]
            for entry in entries:
                require(isinstance(entry,list) and len(entry)==3,"invalid temporal entry")
                values=tuple(map(temporal_number,entry))
                require(values[0]<=values[1]<=values[2],"invalid temporal bounds")
                temporal.append(values)
        physical, previous, total = 8, -1, 0
        record_digest=hashlib.sha256();cached_key=None;cached_raw=None
        for block_id, position in enumerate(index):
            require(type(position) is int and position == physical and physical + 52 <= offset,
                    "invalid block offset")
            f.seek(physical)
            header = read_exact(f, 52)
            require(header[:4] == b"BLK1" and header[5:8] == b"\0\0\0", "bad block header")
            count, raw_size, packed_size = struct.unpack_from("<III", header, 8)
            require(0 < raw_size <= 8 * 1024**2 and 0 < packed_size <= 8 * 1024**2
                    and 0 < count <= raw_size // 8
                    and physical + 52 + packed_size <= offset, "bad block sizes")
            stored=read_exact(f, packed_size)
            key=(header[4],raw_size,stored)
            if reuse_decoded_blocks and key==cached_key:payload=cached_raw
            else:
                payload=decode(header[4],stored,raw_size)
            require(hashlib.sha256(payload).digest() == header[20:52], "block hash mismatch")
            if reuse_decoded_blocks:cached_key,cached_raw=key,payload
            record_digest.update(payload)
            cursor, found = 0, 0
            low=high=latest=None
            # Count physical decoded records to the end of the block, not by
            # iterating the declared block count.
            while cursor < len(payload):
                require(cursor + 8 <= len(payload), "truncated record header")
                section, n = struct.unpack_from("<II", payload, cursor)
                cursor += 8
                require(0 < n <= 1024**2 and cursor + n <= len(payload)
                        and previous <= section < len(sections)
                        and "sectionNotes" in sections[section], "invalid record")
                note = load_json(payload[cursor:cursor + n])
                require(isinstance(note, list) and len(note) >= 3
                        and type(note[0]) in (int, Decimal) and type(note[1]) is int
                        and type(note[2]) in (int, Decimal), "invalid note array")
                if temporal is not None:
                    t=temporal_number(str(note[0]))
                    end=temporal_end(note)
                    low=t if low is None else min(low,t)
                    high=t if high is None else max(high,t)
                    latest=end if latest is None else max(latest,end)
                cursor += n
                previous = section
                found += 1
                total += 1
                require(total <= max_notes and total <= expected, "note budget/count exceeded")
            require(found == count, "declared block count differs from actual records")
            require(temporal is None or temporal[block_id]==(low,high,latest),
                    "temporal index differs from actual records")
            physical += 52 + packed_size
        require(physical == offset and total == expected, "final layout or count mismatch")
        return {"actual_notes": total, "blocks": len(index), "record_sha256":record_digest.hexdigest(), "valid": True}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("chart")
    p.add_argument("--max-notes", type=int, default=10_000_000)
    args = p.parse_args()
    try:
        print(json.dumps(validate(args.chart, args.max_notes)))
    except (ValueError, OSError, zlib.error, lzma.LZMAError, RecursionError, EOFError) as exc:
        p.exit(1, "Invalid GHX: " + str(exc) + "\n")
