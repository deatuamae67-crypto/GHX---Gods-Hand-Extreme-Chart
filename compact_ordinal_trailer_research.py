"""Research-only compact GHXO trailer. No change to note or index bytes.

Canonical reversed uint64 LEB128 index extent followed by a fixed GHX7
marker. The prefix extent is inferred from the physical file size. This
module validates framing only, not the contents of the prefix or index.
"""
import io
from dataclasses import dataclass
from compact_global_ordinal_research import varint, read_var, require, LIMIT

MAGIC = b'GHX7'
MIN_PREFIX = 60
MIN_INDEX = 105
MAX_TRAILER = 14

@dataclass(frozen=True)
class Extent:
    prefix: int
    index: int
    trailer: int


def encode(index_size):
    require(type(index_size) is int and MIN_INDEX <= index_size <= LIMIT, 'index extent')
    return varint(index_size)[::-1] + MAGIC


def read_extent(stream, size):
    """Read at most 14 final bytes; never scan the prefix or index."""
    require(type(size) is int and MIN_PREFIX+MIN_INDEX+5 <= size <= LIMIT, 'archive extent')
    n = min(size, MAX_TRAILER)
    stream.seek(size-n)
    tail = stream.read(n)
    require(len(tail) == n and tail[-4:] == MAGIC, 'compact trailer magic or extent')
    reader = io.BytesIO(tail[:-4][::-1])
    index = read_var(reader.read)
    trailer = 4+reader.tell()
    require(MIN_INDEX <= index <= size-trailer-MIN_PREFIX, 'index extent')
    require(tail[-trailer:] == encode(index), 'noncanonical compact trailer')
    return Extent(size-trailer-index,index,trailer)
