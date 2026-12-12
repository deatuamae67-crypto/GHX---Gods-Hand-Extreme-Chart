"""Independent slot-by-slot check of the strict explicit note profile.

Framing, dictionary parsing and generic byte decompression are shared with
the existing readers. The sequential slot walker independently consumes
IDs without calling View.verify, record_at, or id_at.
Records yielded during scanning are provisional; only an exhausted scan has
an audit report. No claim of external leaderboard approval is made.
"""
import hashlib
import struct
import explicit_id_profile_research as base
import explicit_id_audit_research as audit

RULESET = 'explicit-occurrence-v1'
require = base.require
PAGE = struct.Struct('<II')  # number of slots, width; followed by packed bytes


class OccurrenceScan:
    def __init__(self, blocks, declared_notes, max_notes, *, version=5):
        require(type(version) is int and version in (3, 4, 5, 6), 'profile version')
        require(type(declared_notes) is int and type(max_notes) is int and
                0 <= declared_notes <= max_notes < 2**64, 'note budget')
        self.report = None
        self._records = self._scan(blocks, declared_notes, version)

    def __iter__(self):
        return self

    def __next__(self):
        return next(self._records)

    def _scan(self, blocks, declared_notes, version):
        ordered = hashlib.sha256()
        packed = hashlib.sha256(b'GHX explicit ID pages v1\0')
        total = slots_bits = packed_bytes = pages = block_count = 0
        previous = -1
        for tag, count, size, digest, wire in blocks:
            require(type(count) is int and 0 < count <= declared_notes-total, 'block count')
            require(isinstance(digest, bytes) and len(digest) == 32, 'block digest extent')
            view = audit.view_for(tag, wire, size, allow_ghe5=version>=4, allow_ghe6=version>=5)
            require(view.rows == count and 1 <= view.width <= 12, 'explicit slot count')
            block_hash = hashlib.sha256(); expanded = found = next_key = 0
            seen = set()
            for page in range(view.pages):
                n = view.page_count(page); width = view.width
                raw = view.page(page)
                require(len(raw) == (n*width+7)//8, 'packed slot extent')
                packed.update(PAGE.pack(n,width)); packed.update(raw)
                pages += 1; packed_bytes += len(raw); slots_bits += n*width
                acc = bits = pos = 0
                for _ in range(n):
                    while bits < width:
                        require(pos < len(raw), 'missing individual slot')
                        acc |= raw[pos] << bits; pos += 1; bits += 8
                    symbol = acc & ((1<<width)-1); acc >>= width; bits -= width
                    require(symbol < len(view.keys), 'slot outside dictionary')
                    if symbol not in seen:
                        require(symbol == next_key, 'first-use order')
                        seen.add(symbol); next_key += 1
                    key = view.keys[symbol]; section = int.from_bytes(key[:4], 'little'); note = key[4:]
                    require(section >= previous, 'section order'); previous = section
                    rec = base.REC.pack(section,len(note))
                    expanded += len(rec)+len(note); found += 1; total += 1
                    require(expanded <= size and found <= count and total <= declared_notes, 'record budget')
                    block_hash.update(rec); block_hash.update(note)
                    ordered.update(rec); ordered.update(note)
                    yield section,note
                require(pos == len(raw) and acc == 0 and bits == len(raw)*8-n*width, 'packed slot termination')
            require(found == count and expanded == size and next_key == len(view.keys), 'block extent')
            require(block_hash.digest() == digest, 'block digest')
            block_count += 1
        require(total == declared_notes and slots_bits >= total, 'occurrence count')
        self.report = dict(ruleset=RULESET, version=version, explicit_occurrences=total,
                           logical_id_bits=slots_bits, packed_id_bytes=packed_bytes,
                           pages=pages, blocks=block_count, record_sha256=ordered.hexdigest(),
                           framed_packed_id_sha256=packed.hexdigest())

    def finish(self):
        """Require the caller to have consumed every occurrence, including duplicates."""
        sentinel = object()
        require(next(self, sentinel) is sentinel and self.report is not None, 'unmatched archive occurrence')
        return dict(self.report)


def compare_records(scan, source_records):
    """Exact ordered comparison to an independent iterable of source records."""
    sentinel = object()
    count = 0
    for record in source_records:
        require(next(scan, sentinel) == record, 'source occurrence mismatch')
        count += 1
    report = scan.finish()
    require(count == report['explicit_occurrences'], 'source count mismatch')
    return dict(report, source_occurrences_compared=count, source_match=True)
