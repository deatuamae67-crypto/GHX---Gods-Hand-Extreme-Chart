"""Compare explicit record streams without trusting declared totals."""
from itertools import zip_longest
from hashlib import sha256
from struct import pack

def verify_records(expected, decoded, *, max_records, max_record_bytes=1<<20):
    """Compare canonical record bytes, preserving order and duplicates.

    Callers must independently serialize every record, including metadata
    required by their schema. This does not certify GHXB wire compatibility.
    """
    if type(max_records) is not int or max_records < 0:
        raise ValueError("invalid record budget")
    if type(max_record_bytes) is not int or not 1 <= max_record_bytes <= 1<<30:
        raise ValueError("invalid record size budget")
    missing = object()
    digest = sha256(b"GHX explicit record verification v1\0")
    count = 0
    for a, b in zip_longest(expected, decoded, fillvalue=missing):
        if count >= max_records:
            raise ValueError("record budget exceeded")
        if a is missing or b is missing:
            raise ValueError("record count mismatch at ordinal %d" % count)
        if type(a) is not bytes or type(b) is not bytes:
            raise TypeError("records must be canonical bytes")
        if max(len(a), len(b)) > max_record_bytes:
            raise ValueError("record size budget exceeded")
        if a != b:
            raise ValueError("record mismatch at ordinal %d" % count)
        digest.update(pack(">Q", len(a)))
        digest.update(a)
        count += 1
    return count, digest.hexdigest()
