"""Reference large integer decoding; counts are not individual note records."""
from ghx_split_numbers import ContextTable, IntegerReader, pair

class BigIntegerReader:
    def __init__(self, table_bits, *, max_bits=71):
        if not 64 <= max_bits <= 1048576:
            raise ValueError("invalid integer bit budget")
        self.small = IntegerReader(table_bits)
        self.large = ContextTable(table_bits)
        self.max_bits = max_bits

    def read(self, reader, context):
        if not self.small.table.flag(reader, pair(context, 0xB16)):
            return self.small.read(reader, context)
        length = self.small.read(reader, pair(context, 0xB17)) + 65
        if length > self.max_bits:
            raise ValueError("integer exceeds configured bit budget")
        previous = 1
        value = 1
        prefix = pair(context, 0xB18)
        for offset in range(length - 1):
            previous = self.large.flag(reader, pair(prefix, 2*min(offset,15)+previous), 60)
            value = (value << 1) | previous
        return value

def validate_v4_total(total):
    if not isinstance(total, int) or not 0 <= total <= 1 << 70:
        raise ValueError("total exceeds v4 reference limit")
    return total
