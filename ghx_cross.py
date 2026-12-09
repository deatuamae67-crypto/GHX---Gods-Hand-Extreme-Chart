"""Codec 19: lane-conditioned predictors, explicit original record order."""
import ghx_columns as c

SUB=(0,1,2,3,7,9,12,13)

def context(lane):
    h=0
    for b in lane:h=(31*h+b)&15
    return h

def transform(raw,mode):
    if not 0<=mode<=3:raise ValueError("invalid cross-field mode")
    cols=[bytearray() for _ in range(5)]
    times=[c.Predictor(1+(mode&1)) for _ in range(16)]
    sustains=[c.Predictor((mode>>1)&1) for _ in range(16)]
    lanes=c.Predictor(1)
    pos=previous=count=0
    while pos<len(raw):
        if pos+8>len(raw):raise ValueError("truncated raw record")
        section,n=c.REC.unpack_from(raw,pos);pos+=8
        note=raw[pos:pos+n];pos+=n
        if not 0<n<=c.NOTE_LIMIT or len(note)!=n or note[:1]!=b"[" or note[-1:]!=b"]":
            raise ValueError("bad raw note")
        fields=note[1:-1].split(b",",3)
        if len(fields)<3:raise ValueError("missing numeric fields")
        ctx=context(fields[1])
        c.put(cols[0],c.signed(section-previous));previous=section
        times[ctx].encode(cols[1],fields[0])
        lanes.encode(cols[2],fields[1])
        sustains[ctx].encode(cols[3],fields[2])
        c.put_blob(cols[4],b","+fields[3] if len(fields)==4 else b"")
        count+=1
    if not count or 24+sum(map(len,cols))>c.LIMIT:raise ValueError("invalid cross-field sizes")
    return count,cols

def encode(raw,mode,choose):
    count,cols=transform(raw,mode)
    head=bytearray([mode]);c.put(head,count);body=bytearray()
    for col in cols:
        codec,packed=choose(bytes(col))
        head.append(codec);c.put(head,len(col));c.put(head,len(packed))
        body+=packed
    return bytes(head+body)

def decode(data,expected,unpack):
    cur=c.Cursor(data);mode=cur.take(1)[0];count=cur.var()
    if mode>3 or not 0<count<=expected//8:raise ValueError("invalid cross-field header")
    entries=[]
    for _ in range(5):
        codec=cur.take(1)[0];n=cur.var();stored=cur.var()
        if codec not in SUB or not 0<stored<=n<=c.LIMIT or n<count:
            raise ValueError("invalid cross-field directory")
        entries.append((codec,n,stored))
    if 24+sum(n for _,n,_ in entries)>c.LIMIT:raise ValueError("cross-field columns exceed limit")
    cols=[c.Cursor(unpack(codec,cur.take(stored),n)) for codec,n,stored in entries]
    if not cur.done():raise ValueError("trailing cross-field payload")
    times=[c.Predictor(1+(mode&1)) for _ in range(16)]
    sustains=[c.Predictor((mode>>1)&1) for _ in range(16)]
    lanes=c.Predictor(1)
    out=bytearray();section=0
    for _ in range(count):
        section+=c.unsign(cols[0].var())
        if not 0<=section<2**32:raise ValueError("invalid section")
        lane=lanes.decode(cols[2]);ctx=context(lane)
        time=times[ctx].decode(cols[1]);sustain=sustains[ctx].decode(cols[3])
        tail=c.get_blob(cols[4])
        if tail and not tail.startswith(b","):raise ValueError("invalid suffix")
        note=b"["+time+b","+lane+b","+sustain+tail+b"]"
        if len(note)>c.NOTE_LIMIT or len(out)+8+len(note)>expected:raise ValueError("cross-field output exceeds limit")
        out+=c.REC.pack(section,len(note))+note
    if len(out)!=expected or not all(col.done() for col in cols):raise ValueError("cross-field size or count mismatch")
    return bytes(out)
