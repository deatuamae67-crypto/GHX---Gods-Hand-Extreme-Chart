"""Bounded, exact payload-size selection over existing GHE page strides.
No wire change, no note grammar change. A smaller page wins a size tie.
"""
import hashlib
import explicit_id_profile_research as base
import compact_explicit_directory_research as directory
import compact_explicit_header_research as header
import explicit_id_audit_research as audit
import extended_explicit_id_research as codecs
import explicit_compression_cache as cache
import tuned_explicit_compression as tuned

STRIDES = directory.STRIDES
DEFAULT_STRIDES = STRIDES
MAX_PAGE_BYTES = 98304
require = base.require


def shape(raw):
    require(0 < len(raw) <= base.MAX, 'source extent')
    pos = rows = 0; keys = set()
    while pos < len(raw):
        require(len(raw)-pos >= base.REC.size, 'short record')
        section, n = base.REC.unpack_from(raw, pos); pos += base.REC.size
        require(0 < n <= base.NOTE and n <= len(raw)-pos, 'note extent')
        keys.add((section, raw[pos:pos+n])); pos += n; rows += 1
        require(len(keys) <= 4096, 'explicit alphabet limit')
    return rows, max(1, (len(keys)-1).bit_length())


def page_bytes(rows, width, stride):
    return (min(rows, stride)*width+7)//8


def choose(raw, strides=DEFAULT_STRIDES, *, version=5, max_page_bytes=MAX_PAGE_BYTES, cache_bytes=cache.DEFAULT_BYTES, compression_search='standard', packing='standard'):
    """Return (tag, wire, report), minimizing full payload bytes among trials.

    Search only the requested legal strides within the packed-ID page budget.
    The budget excludes dictionary and codec working memory. It is not a
    total-memory or latency bound. No complete-file size optimality claim.
    """
    strides = tuple(strides)
    require(type(version) is int and version in (3,4,5), 'explicit version')
    require(packing in header.PACKING and (version == 5 or packing == 'standard'), 'GHE6 packing')
    require(type(max_page_bytes) is int and 1 <= max_page_bytes <= MAX_PAGE_BYTES, 'page byte budget')
    require(bool(strides) and len(set(strides)) == len(strides) and all(type(s) is int and s in STRIDES for s in strides), 'stride search')
    rows, width = shape(raw)
    eligible = tuple(sorted(s for s in strides if page_bytes(rows,width,s) <= max_page_bytes))
    require(bool(eligible), 'no stride fits page byte budget')
    require(compression_search in ('standard','tuned'), 'compression search')
    compressor = cache.CompressionCache(tuned.stored if compression_search == 'tuned' else codecs.stored, cache_bytes)
    def candidates():
        if version == 5:
            # GHE6 has the same payload and a strictly smaller header than
            # GHE5, whose dictionary choice includes the GHE4 representation.
            for wire, meta in header.direct_candidates(bytes(raw), eligible, compressor=compressor, packing=packing):
                yield audit.GHE6_TAG, wire, meta
            return
        digest = hashlib.sha256(raw).digest()
        for parent, _ in directory.candidates(raw, eligible, compressor=compressor):
            tag, wire = audit.select_payload(parent, len(raw), allow_ghe5=version >= 4, compressor=compressor)
            view = audit.view_for(tag, wire, len(raw), allow_ghe5=version >= 4)
            view.verify(digest)
            yield tag, wire, dict(view.audit(), stride=view.stride)

    trials = []
    best = None
    for tag, wire, meta in candidates():
        stride = meta['stride']
        require(meta['explicit_ids'] == rows and meta['bits_per_id'] == width and stride in eligible,
                'candidate shape')
        maximum = page_bytes(rows, width, stride)
        require(maximum <= max_page_bytes, 'candidate page budget')
        info = dict(meta, max_raw_page_bytes=maximum, tag=tag)
        trials.append(dict(stride=stride, payload_bytes=len(wire), max_raw_page_bytes=maximum, tag=tag))
        rank = (len(wire), maximum, stride, tag)
        if best is None or rank < best[0]:
            best = (rank, tag, wire, info)
    require(best is not None, 'no eligible explicit payload')
    _, tag, wire, report = best
    report['trials'] = trials
    report['max_page_bytes'] = max_page_bytes
    report['compression_cache'] = compressor.report()
    report['compression_search'] = compression_search
    return tag, wire, report
