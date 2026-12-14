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
            block_hash = hashlib.sha256()
            expanded = found = 0
            # First-use order makes the set of seen symbols a dense prefix.
            # Cache only short dictionary values, never occurrences or pages.
            # The cache is bounded by the 4,096-key limit and reset per block.
            decoded = []
            key_count = len(view.keys)
            mask = (1 << view.width) - 1
            for page in range(view.pages):
                n = view.page_count(page); width = view.width
                raw = view.page(page)
                require(0 < n <= count - found, 'page count')
                require(len(raw) == (n*width+7)//8, 'packed slot extent')
                packed.update(PAGE.pack(n,width)); packed.update(raw)
                pages += 1; packed_bytes += len(raw); slots_bits += n*width
                acc = bits = pos = 0
                for _ in range(n):
                    while bits < width:
                        require(pos < len(raw), 'missing individual slot')
                        acc |= raw[pos] << bits; pos += 1; bits += 8
                    symbol = acc & mask
                    acc >>= width
                    bits -= width
                    if symbol >= len(decoded):
                        require(symbol < key_count, 'slot outside dictionary')
                        require(symbol == len(decoded), 'first-use order')
                        key = view.keys[symbol]
                        section = int.from_bytes(key[:4], 'little')
                        header = base.REC.pack(section, len(key)-4)
                        if len(key) <= 132:
                            note = key[4:]
                            decoded.append((section, note, header + note))
                        else:
                            decoded.append((section, None, header))
                    section, note, framed = decoded[symbol]
                    require(section >= previous, 'section order')
                    previous = section
                    if note is None:
                        note = view.keys[symbol][4:]
                        block_hash.update(framed)
                        ordered.update(framed)
                        framed = note
                    expanded += base.REC.size + len(note)
                    require(expanded <= size, 'record budget')
                    block_hash.update(framed)
                    ordered.update(framed)
                    yield section, note
                found += n
                total += n
                require(pos == len(raw) and acc == 0 and bits == len(raw)*8-n*width, 'packed slot termination')
            require(found == count and expanded == size and len(decoded) == key_count, 'block extent')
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
