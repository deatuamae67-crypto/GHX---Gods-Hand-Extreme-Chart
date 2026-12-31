"""GHXB v4 continuation decisions for an already decoded first block.

The caller supplies the lane and first-block length from the surrounding
cell model. This component handles no JSON, note attributes or v5 records.
Discard the stream and model on any decoding failure.
"""
from ghx_split_numbers import ContextTable, pair

BLOCK = 1 << 20
MAX = 1 << 70


def split_cell(size):
    if type(size) is not int or not 1 <= size <= MAX:
        raise ValueError("invalid cell size")
    extra, remainder = divmod(size - 1, BLOCK)
    return remainder + 1, extra


class Continuations:
    def __init__(self, notes, cells, *, lanes, decision_budget):
        if any(type(x) is not int for x in (notes, cells, lanes, decision_budget)):
            raise ValueError("integer limits required")
        if not (0 <= notes <= MAX and 0 <= cells <= min(notes, 2**64-1)
                and bool(notes) == bool(cells) and 1 <= lanes <= 2**24
                and decision_budget >= cells):
            raise ValueError("invalid continuation limits")
        self.notes = notes
        self.cells = cells
        self.lanes = lanes
        self.remaining = decision_budget
        self._previous = {}
        self._table = ContextTable(14)

    def read(self, reader, lane, first):
        return self._transfer(reader, lane, first)

    def write(self, writer, lane, size):
        """Encode continuation decisions only, after coding split_cell(size)[0]."""
        first, extra = split_cell(size)
        if (size + self.cells - 1 > self.notes or
                (self.cells == 1 and size != self.notes) or
                extra + self.cells > self.remaining):
            raise ValueError("cell exceeds stream totals or decision budget")

        class Output:
            index = 0

            def bit(self, probability):
                decision = int(self.index < extra)
                writer.bit(probability, decision)
                self.index += 1
                return decision

        output = Output()
        return self._transfer(output, lane, first)

    def _transfer(self, stream, lane, first):
        if type(lane) is not int or not 0 <= lane < self.lanes:
            raise ValueError("invalid lane")
        room = self.notes - self.cells + 1
        if not self.cells or type(first) is not int or not 1 <= first <= min(BLOCK, room):
            raise ValueError("invalid first block")
        maximum = (room - first) // BLOCK
        previous = self._previous.get(lane, 0)
        base = pair(0xF00, min(lane, 63))
        extra = 0
        while True:
            if self.remaining < self.cells:
                raise ValueError("continuation decision budget exhausted")
            distance = extra - previous
            bucket = 0 if distance < 0 else 1 if distance == 0 else 2 + distance.bit_length()
            self.remaining -= 1
            if not self._table.flag(stream, pair(base, bucket), 60):
                break
            if extra >= maximum:
                raise ValueError("continuation exceeds remaining notes")
            extra += 1
        size = first + extra * BLOCK
        if self.cells == 1 and size != self.notes:
            raise ValueError("final cell does not exhaust totals")
        self._previous[lane] = extra
        self.cells -= 1
        self.notes -= size
        return size

    def finish(self):
        if self.cells or self.notes:
            raise ValueError("incomplete cell stream")
