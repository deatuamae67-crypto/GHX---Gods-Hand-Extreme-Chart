"""Bounded shortest-path search over proposed GHE6 block boundaries.

Research only. Costs are actual payloads plus revision-4 block framing,
not global archive bytes. No change to individual note serialization.
"""
import hashlib
import vocabulary_boundary_research as v

MAX_EDGES = 128


def graph(rows, proposed, budget=MAX_EDGES):
    """Keep every baseline edge, then add deterministic short-span edges."""
    v.p.require(type(rows) is int and rows > 0, 'row count')
    v.p.require(type(budget) is int and 1 <= budget <= MAX_EDGES, 'edge budget')
    mandatory = set(); nodes = {0, rows}
    for _, cuts in proposed:
        v.p.require(len(cuts) <= v.MAX_CUTS and all(type(c) is int and 0 < c < rows for c in cuts)
                    and tuple(sorted(set(cuts))) == cuts, 'boundary sequence')
        edges = (0,) + cuts + (rows,)
        v.p.require(not cuts or all(b-a >= v.MIN_ROWS for a,b in zip(edges,edges[1:])), 'boundary spacing')
        nodes.update(cuts); mandatory.update(zip(edges,edges[1:]))
    v.p.require((0, rows) in mandatory and len(mandatory) <= budget, 'baseline edge budget')
    nodes = sorted(nodes)
    optional = [(a,b) for i,a in enumerate(nodes) for b in nodes[i+1:]
                if b-a >= v.MIN_ROWS and (a,b) not in mandatory]
    optional.sort(key=lambda e:(e[1]-e[0], e))
    edges = mandatory | set(optional[:budget-len(mandatory)])
    return nodes, sorted(edges), len(mandatory), len(mandatory)+len(optional)


def shortest(nodes, costs):
    """Exact DAG minimum for evaluated edges; ties prefer fewer blocks."""
    incoming = {n: [] for n in nodes}
    for (a,b),cost in costs.items():
        v.p.require(a in incoming and b in incoming and a < b and type(cost) is int and cost > 0, 'edge cost')
        incoming[b].append((a,cost))
    best = {nodes[0]: (0,0,(nodes[0],))}
    for b in nodes[1:]:
        options = [(best[a][0]+cost,best[a][1]+1,best[a][2]+(b,))
                   for a,cost in incoming[b] if a in best]
        if options: best[b] = min(options)
    v.p.require(nodes[-1] in best, 'no complete partition')
    cost, _, path = best[nodes[-1]]
    return cost,path


def choose(raw, rows, stride=65536, budget=MAX_EDGES):
    v.p.require(type(stride) is int and stride in v.h.STRIDES, 'stride')
    offsets, proposed = v.proposals(raw,rows)
    nodes, edges, mandatory, possible = graph(rows,proposed,budget)
    def encode(a,b):
        part = raw[offsets[a]:offsets[b]]
        candidates = v.h.candidates(part,(stride,))
        v.p.require(len(candidates)==1,'candidate missing')
        wire,meta = candidates[0]
        v.p.require(meta['explicit_ids']==b-a and meta['logical_id_bits']>=b-a,'occurrence count')
        v.p.require(v.h.decode(wire,len(part))==part,'record inverse')
        return v.Block(part,b-a,wire)
    # Retain scalar costs only; re-encode winning intervals, not all payloads.
    costs = {edge:encode(*edge).framed_bytes for edge in edges}
    baseline = min(sum(costs[a,b] for a,b in zip((0,)+cuts,cuts+(rows,))) for _,cuts in proposed)
    size,path = shortest(nodes,costs)
    blocks = tuple(encode(a,b) for a,b in zip(path,path[1:]))
    v.p.require(all(block.framed_bytes==costs[a,b] for block,a,b in zip(blocks,path,path[1:])), 'cost changed')
    sha=hashlib.sha256()
    for block in blocks:sha.update(block.raw)
    v.p.require(size<=baseline and sum(b.rows for b in blocks)==rows and sha.digest()==hashlib.sha256(raw).digest(),'source identity')
    return blocks,dict(framed_bytes=size,baseline_bytes=baseline,cuts=list(path[1:-1]),nodes=len(nodes),
                       evaluated_edges=len(edges),mandatory_edges=mandatory,possible_edges=possible,
                       complete_graph=len(edges)==possible,selected_reencodes=len(blocks))
