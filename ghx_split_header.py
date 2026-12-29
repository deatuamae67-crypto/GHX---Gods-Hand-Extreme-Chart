"""Read declared GHXB v4 totals, without claiming record verification."""
import io
from ghx_split_probe import inspect_maximum
from ghx_split_range import MaximumRangeReader
from ghx_split_big_numbers import BigIntegerReader, validate_v4_total
from ghx_split_numbers import IntegerReader

def read_declared_totals(data, *, max_bytes=64 << 20):
    return read_stream_totals(io.BytesIO(data), max_bytes=max_bytes)


def read_stream_totals(stream, *, max_bytes=64 << 20):
    # Four seed bytes plus at most two renormalization bytes per decision.
    # Retain the envelope header too, and exclude the CRC on small inputs.
    prefix = bytearray()

    class Capture:
        def read(self, size):
            chunk = stream.read(size)
            if len(prefix) < 521:
                prefix.extend(chunk[:521 - len(prefix)])
            return chunk

    info = inspect_maximum(Capture(), max_bytes=max_bytes)
    if info["version"] != 4:
        raise ValueError("only v4 totals supported")
    reader = MaximumRangeReader(memoryview(prefix)[5:5 + info["payload_bytes"]], decision_budget=256)
    notes = validate_v4_total(BigIntegerReader(10).read(reader, 0xC0))
    cells = IntegerReader(10).read(reader, 0xC2)
    if cells > notes or bool(cells) != bool(notes):
        raise ValueError("inconsistent declared totals")
    return dict(info, declared_notes=notes, declared_cells=cells)


def write_declared_totals(writer, notes, cells):
    """Emit the first two fields into an ongoing Maximum range stream.

    Does not finalize the stream or create a playable chart. Reuse the
    decoder's context transitions to avoid separate probability models.
    """
    if type(notes) is not int or type(cells) is not int:
        raise ValueError("expected integer totals")
    validate_v4_total(notes)
    if not 0 <= cells <= min(notes, 2**64 - 1) or bool(notes) != bool(cells):
        raise ValueError("inconsistent declared totals")

    def fields(value, width):
        for shift in reversed(range(width)):
            yield (value >> shift) & 1

    def small(value):
        length = value.bit_length()
        yield from fields(length, 7)
        yield from fields(value, max(0, length - 1))

    def decisions():
        length = notes.bit_length()
        yield int(length > 64)
        if length > 64:
            yield from small(length - 65)
            yield from fields(notes, length - 1)
        else:
            yield from small(notes)
        yield from small(cells)

    bits = iter(decisions())

    class Emit:
        def bit(self, probability):
            decision = next(bits)
            writer.bit(probability, decision)
            return decision

    emit = Emit()
    actual = (BigIntegerReader(10).read(emit, 0xC0), IntegerReader(10).read(emit, 0xC2))
    if actual != (notes, cells) or next(bits, None) is not None:
        raise RuntimeError("integer model mismatch")
