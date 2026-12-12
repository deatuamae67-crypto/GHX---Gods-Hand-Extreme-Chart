"""Streaming audit of strict explicit-ID blocks, independent of the container.
Visitor callbacks see provisional records until all digest checks succeed.
"""
import hashlib
import explicit_id_profile_research as base
import compact_explicit_directory_research as explicit
import compact_explicit_dictionary_research as dictionary
import compact_explicit_header_research as header

TAG = 54
GHE5_TAG = 55
GHE6_TAG = 56


def select_payload(wire, expected, *, allow_ghe5=False, allow_ghe6=False, compressor=None):
    """Keep the original explicit page grammar, selecting the smallest permitted payload."""
    choices = [(TAG, wire)]
    if allow_ghe5 or allow_ghe6:
        candidate = dictionary.compact(wire, expected, compressor=compressor)
        choices.append((GHE5_TAG, candidate))
        if allow_ghe6:
            choices.append((GHE6_TAG, header.compact(candidate, expected)))
    return min(choices, key=lambda item: (len(item[1]), item[0]))


def view_for(tag, payload, expected, *, allow_ghe5=False, allow_ghe6=False):
    if tag == TAG:
        return explicit.View(payload, expected)
    if (allow_ghe5 or allow_ghe6) and tag == GHE5_TAG:
        return dictionary.View(payload, expected)
    if allow_ghe6 and tag == GHE6_TAG:
        return header.View(payload, expected)
    raise ValueError('explicit profile/block mismatch')


def audit_blocks(blocks, declared_notes, max_notes, *, record_check=None, allow_ghe5=False, allow_ghe6=False):
    require = base.require
    require(type(declared_notes) is int and type(max_notes) is int
            and 0 <= declared_notes <= max_notes < 2**64, 'explicit note budget')
    sha = hashlib.sha256()
    totals = dict(actual_notes=0, explicit_ids=0, blocks=0, raw_record_bytes=0,
                  logical_id_bits=0, packed_id_bytes=0, stored_page_bytes=0,
                  directory_bytes=0, dictionary_bytes=0, header_bytes=0,
                  payload_bytes=0, max_raw_page_bytes=0)
    widths = {}; tag_counts = {}; stride_counts = {}
    previous = -1

    def visit(section, note):
        nonlocal previous
        require(section >= previous, 'explicit record order')
        previous = section
        if record_check is not None:
            record_check(section, note)
        sha.update(base.REC.pack(section, len(note)))
        sha.update(note)

    for tag, count, size, digest, payload in blocks:
        require(type(count) is int and 0 < count <= declared_notes - totals['actual_notes'],
                'explicit block count')
        require(isinstance(digest, bytes) and len(digest) == 32, 'block digest extent')
        view = view_for(tag, payload, size, allow_ghe5=allow_ghe5, allow_ghe6=allow_ghe6)
        require(view.rows == count, 'explicit ID count')
        view.verify(digest, visitor=visit)
        stats = view.audit()
        require(stats['explicit_ids'] == count and stats['logical_id_bits'] == count * view.width,
                'explicit ID accounting')
        require(stats['payload_bytes'] == view.header_size + stats['dictionary_bytes'] +
                stats['directory_bytes'] + stats['stored_page_bytes'], 'explicit payload accounting')
        totals['actual_notes'] += count
        totals['blocks'] += 1
        totals['raw_record_bytes'] += size
        totals['header_bytes'] += view.header_size
        for key in ('explicit_ids', 'logical_id_bits', 'packed_id_bytes', 'stored_page_bytes',
                    'directory_bytes', 'dictionary_bytes', 'payload_bytes'):
            totals[key] += stats[key]
        widths[view.width] = widths.get(view.width, 0) + count
        tag_counts[tag] = tag_counts.get(tag, 0) + 1
        stride_counts[view.stride] = stride_counts.get(view.stride, 0) + 1
        totals['max_raw_page_bytes'] = max(totals['max_raw_page_bytes'], (min(view.rows,view.stride)*view.width+7)//8)
    require(totals['actual_notes'] == totals['explicit_ids'] == declared_notes,
            'explicit total mismatch')
    require(sum(widths.values()) == declared_notes and
            sum(width * count for width, count in widths.items()) == totals['logical_id_bits'],
            'explicit width accounting')
    return dict(totals, width_counts=widths, tag_counts=tag_counts, stride_counts=stride_counts, record_sha256=sha.hexdigest())


def physical_report(report, prefix_bytes, index_bytes, trailer_bytes):
    """Account for every physical byte of a verified archive, no estimates."""
    require = base.require
    require(all(type(v) is int and v >= 0 for v in (prefix_bytes, index_bytes, trailer_bytes)),
            'physical extent')
    require(prefix_bytes >= report['payload_bytes'], 'prefix extent')
    total = prefix_bytes + index_bytes + trailer_bytes
    return dict(report, prefix_bytes=prefix_bytes, index_bytes=index_bytes,
                trailer_bytes=trailer_bytes, total_bytes=total,
                prefix_framing_bytes=prefix_bytes-report['payload_bytes'],
                physical_bits_per_note=8*total/report['actual_notes'] if report['actual_notes'] else None)
