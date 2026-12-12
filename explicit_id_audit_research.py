"""Streaming audit of strict explicit-ID blocks, independent of the container.
Visitor callbacks see provisional records until all digest checks succeed.
"""
import hashlib
import explicit_id_profile_research as base
import compact_explicit_directory_research as explicit

TAG = 54


def audit_blocks(blocks, declared_notes, max_notes, *, record_check=None):
    require = base.require
    require(type(declared_notes) is int and type(max_notes) is int
            and 0 <= declared_notes <= max_notes < 2**64, 'explicit note budget')
    sha = hashlib.sha256()
    totals = dict(actual_notes=0, explicit_ids=0, blocks=0, raw_record_bytes=0,
                  logical_id_bits=0, packed_id_bytes=0, stored_page_bytes=0,
                  directory_bytes=0, dictionary_bytes=0, header_bytes=0,
                  payload_bytes=0)
    widths = {}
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
        require(tag == TAG, 'explicit profile/block mismatch')
        require(type(count) is int and 0 < count <= declared_notes - totals['actual_notes'],
                'explicit block count')
        require(isinstance(digest, bytes) and len(digest) == 32, 'block digest extent')
        view = explicit.View(payload, size)
        require(view.rows == count, 'explicit ID count')
        view.verify(digest, visitor=visit)
        stats = view.audit()
        require(stats['explicit_ids'] == count and stats['logical_id_bits'] == count * view.width,
                'explicit ID accounting')
        require(stats['payload_bytes'] == base.HEAD.size + stats['dictionary_bytes'] +
                stats['directory_bytes'] + stats['stored_page_bytes'], 'explicit payload accounting')
        totals['actual_notes'] += count
        totals['blocks'] += 1
        totals['raw_record_bytes'] += size
        totals['header_bytes'] += base.HEAD.size
        for key in ('explicit_ids', 'logical_id_bits', 'packed_id_bytes', 'stored_page_bytes',
                    'directory_bytes', 'dictionary_bytes', 'payload_bytes'):
            totals[key] += stats[key]
        widths[view.width] = widths.get(view.width, 0) + count
    require(totals['actual_notes'] == totals['explicit_ids'] == declared_notes,
            'explicit total mismatch')
    require(sum(widths.values()) == declared_notes and
            sum(width * count for width, count in widths.items()) == totals['logical_id_bits'],
            'explicit width accounting')
    return dict(totals, width_counts=widths, record_sha256=sha.hexdigest())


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
