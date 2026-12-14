"""Joint boundary and page-size search; unchanged GHE6 wire format."""
import hashlib
import boundary_dp_research as dp
import explicit_compression_cache as cache
import extended_explicit_id_research as codecs
import tuned_explicit_compression as tuned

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


def choose_many(raw, rows, caps, *, budget=dp.MAX_EDGES, cache_bytes=cache.DEFAULT_BYTES,
                compression_search='standard'):
    """Solve each page cap independently on one graph and one set of costs.

    Returns ({cap: (blocks, report)}, work). Only the exact scalar rank for
    each (edge, stride) survives exploration. Replay each winning interval
    and stride once, even when several caps selected it. Separate ordinal
    intervals always have separate ID streams, including identical records.
    """
    limits = {}
    for cap in caps:
        v.p.require(type(cap) is int and MIN_PAGE_BYTES <= cap <= MAX_PAGE_BYTES, 'page cap')
        limits[cap] = None
    v.p.require(bool(limits), 'empty cap set')
    v.p.require(compression_search in ('standard', 'tuned'), 'compression search')
    compress = cache.CompressionCache(
        tuned.stored if compression_search == 'tuned' else codecs.stored, cache_bytes)
    offsets, proposed = v.proposals(raw, rows)
    nodes, edges, mandatory, possible = dp.graph(rows, proposed, budget)
    widths = {}
    ranks = {}

    def encode(a, b, part, strides):
        found = {}
        for wire, meta in v.h.direct_candidates(part, strides, compressor=compress):
            stride = meta['stride']
            width = widths[a, b]
            v.p.require(stride in strides and stride not in found
                        and meta['bits_per_id'] == width and meta['explicit_ids'] == b-a
                        and meta['logical_id_bits'] == (b-a)*width, 'candidate accounting')
            block = v.Block(part, b-a, wire)
            peak = page_bytes(b-a, width, stride)
            found[stride] = (block, (block.framed_bytes, peak, stride))
        v.p.require(len(found) == len(strides), 'candidate missing')
        return found

    for a, b in edges:
        part = raw[offsets[a]:offsets[b]]
        widths[a, b] = width = shape(part, b-a)
        # Tight budgets may require 256/1024, absent from looser searches.
        union = sorted({s for cap in limits for s in strides_for(b-a, width, cap)})
        for stride, (_, rank) in encode(a, b, part, union).items():
            ranks[a, b, stride] = rank

    digest = hashlib.sha256(raw).digest()
    winners = {}
    output = {}
    independent_trials = independent_replays = 0
    for cap in limits:
        costs, fixed, best, baseline = {}, {}, {}, {}
        trials = 0
        for a, b in edges:
            strides = strides_for(b-a, widths[a, b], cap)
            trials += len(strides)
            fixed_rank = baseline[a, b] = ranks[a, b, strides[-1]]
            rank = best[a, b] = min(ranks[a, b, s] for s in strides)
            v.p.require(rank[1] <= cap and fixed_rank[1] <= cap, 'page budget')
            costs[a, b], fixed[a, b] = rank[0], fixed_rank[0]
        fixed_size, fixed_path = dp.shortest(nodes, fixed)
        size, path = dp.shortest(nodes, costs)
        blocks, selected = [], []
        sha = hashlib.sha256()
        for a, b in zip(path, path[1:]):
            expected, peak, stride = best[a, b]
            key = (a, b, stride)
            if key not in winners:
                part = raw[offsets[a]:offsets[b]]
                block, rank = encode(a, b, part, (stride,))[stride]
                v.p.require(rank == best[a, b], 'cost changed')
                winners[key] = block
            block = winners[key]
            blocks.append(block)
            sha.update(block.raw)
            selected.append(dict(first=a, rows=b-a, stride=stride, max_page_bytes=peak,
                                 framed_bytes=expected))
        v.p.require(size <= fixed_size and sum(b.framed_bytes for b in blocks) == size
                    and sum(b.rows for b in blocks) == rows and sha.digest() == digest,
                    'source identity')
        output[cap] = (tuple(blocks), dict(
            framed_bytes=size, fixed_bytes=fixed_size, cuts=list(path[1:-1]),
            fixed_cuts=list(fixed_path[1:-1]), evaluated_edges=len(edges), mandatory_edges=mandatory,
            possible_edges=possible, encoded_candidates=trials, selected_reencodes=len(blocks),
            max_page_bytes=max(item['max_page_bytes'] for item in selected),
            fixed_max_page_bytes=max(baseline[a, b][1] for a, b in zip(fixed_path, fixed_path[1:])),
            page_cap=cap, selected=selected))
        independent_trials += trials
        independent_replays += len(blocks)
    return output, dict(encoded_candidates=len(ranks), independent_candidates=independent_trials,
                        selected_reencodes=len(winners), independent_reencodes=independent_replays,
                        compression_cache=compress.report())


def choose(raw, rows, *, max_page_bytes=MAX_PAGE_BYTES, budget=dp.MAX_EDGES,
           cache_bytes=cache.DEFAULT_BYTES, compression_search='standard'):
    """Single-budget API. The page cap bounds expanded ID pages only."""
    output, _ = choose_many(raw, rows, (max_page_bytes,), budget=budget, cache_bytes=cache_bytes,
                            compression_search=compression_search)
    return output[max_page_bytes]
