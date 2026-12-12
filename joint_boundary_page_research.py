"""Joint boundary and page-size search; unchanged GHE6 wire format."""
import hashlib
import boundary_dp_research as dp

v = dp.v
STRIDES = (4096, 16384, 65536)
MAX_PAGE_BYTES = 98304
MIN_PAGE_BYTES = 384


def shape(raw, rows):
    keys = set(); pos = count = 0
    while pos < len(raw):
        v.p.require(pos+8<=len(raw), 'short record')
        section, n = v.p.REC.unpack_from(raw, pos)
        end = pos+8+n
        v.p.require(0<n<=v.p.MAX_NOTE and end<=len(raw), 'record extent')
        keys.add((section, raw[pos+8:end])); pos=end; count+=1
    v.p.require(count==rows and 1<=len(keys)<=v.p.MAX_KEYS, 'record shape')
    return max(1,(len(keys)-1).bit_length())


def page_bytes(rows,width,stride):
    return (min(rows,stride)*width+7)//8


def strides_for(rows,width,cap):
    v.p.require(type(rows) is int and rows>0 and type(width) is int and 1<=width<=12,'page shape')
    v.p.require(type(cap) is int and MIN_PAGE_BYTES<=cap<=MAX_PAGE_BYTES,'page cap')
    allowed=tuple(s for s in v.h.STRIDES if page_bytes(rows,width,s)<=cap)
    v.p.require(bool(allowed),'no admissible stride')
    preferred=tuple(s for s in STRIDES if s in allowed) or (allowed[-1],)
    # Same single-page geometry: retain largest representative.
    return tuple(s for s in preferred if s<rows or s==preferred[-1])


def choose(raw,rows,*,max_page_bytes=MAX_PAGE_BYTES,budget=dp.MAX_EDGES):
    """Minimize framed bytes within graph/stride search and page cap.

    Compare against largest admissible stride per edge on the same graph.
    Keep scalar costs and selected stride; re-encode winning intervals.
    The cap bounds expanded ID pages only, not total working memory.
    """
    v.p.require(type(max_page_bytes) is int and MIN_PAGE_BYTES<=max_page_bytes<=MAX_PAGE_BYTES,'page cap')
    offsets,proposed=v.proposals(raw,rows)
    nodes,edges,mandatory,possible=dp.graph(rows,proposed,budget)
    costs={}; fixed={}; settings={}; trials=0

    def encode(a,b,strides):
        part=raw[offsets[a]:offsets[b]]
        choices=v.h.candidates(part,strides)
        v.p.require(len(choices)==len(strides),'candidate missing')
        found={}
        for wire,meta in choices:
            stride=meta['stride']; width=meta['bits_per_id']
            maximum=page_bytes(b-a,width,stride)
            v.p.require(stride in strides and stride not in found and maximum<=max_page_bytes
                        and meta['explicit_ids']==b-a and meta['logical_id_bits']>=b-a,'candidate accounting')
            v.p.require(v.h.decode(wire,len(part))==part,'record inverse')
            found[stride]=(v.Block(part,b-a,wire),maximum)
        return found

    for a,b in edges:
        width=shape(raw[offsets[a]:offsets[b]],b-a)
        strides=strides_for(b-a,width,max_page_bytes)
        choices=encode(a,b,strides); trials+=len(choices)
        baseline=choices[strides[-1]]
        fixed[a,b]=baseline[0].framed_bytes
        stride=min(choices,key=lambda s:(choices[s][0].framed_bytes,choices[s][1],s))
        block,maximum=choices[stride]
        costs[a,b]=block.framed_bytes
        settings[a,b]=(stride,maximum,baseline[1])
    fixed_size,fixed_path=dp.shortest(nodes,fixed)
    size,path=dp.shortest(nodes,costs)
    blocks=[]; selected=[]; sha=hashlib.sha256()
    for a,b in zip(path,path[1:]):
        stride,maximum,_=settings[a,b]
        block,peak=encode(a,b,(stride,))[stride]
        v.p.require(block.framed_bytes==costs[a,b] and peak==maximum,'cost changed')
        blocks.append(block); sha.update(block.raw)
        selected.append(dict(first=a,rows=b-a,stride=stride,max_page_bytes=peak,framed_bytes=block.framed_bytes))
    v.p.require(size<=fixed_size and sum(b.rows for b in blocks)==rows
                and sha.digest()==hashlib.sha256(raw).digest(),'source identity')
    return tuple(blocks),dict(framed_bytes=size,fixed_bytes=fixed_size,cuts=list(path[1:-1]),
        fixed_cuts=list(fixed_path[1:-1]),evaluated_edges=len(edges),mandatory_edges=mandatory,
        possible_edges=possible,encoded_candidates=trials,selected_reencodes=len(blocks),
        max_page_bytes=max(item['max_page_bytes'] for item in selected),
        fixed_max_page_bytes=max(settings[a,b][2] for a,b in zip(fixed_path,fixed_path[1:])),
        page_cap=max_page_bytes,selected=selected)
