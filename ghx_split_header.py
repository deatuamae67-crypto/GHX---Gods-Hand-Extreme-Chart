"""Read declared GHXB v4 totals, without claiming record verification."""
import io
from ghx_split_probe import inspect_maximum
from ghx_split_range import MaximumRangeReader
from ghx_split_big_numbers import BigIntegerReader, validate_v4_total
from ghx_split_numbers import IntegerReader

def read_declared_totals(data, *, max_bytes=64 << 20):
    info = inspect_maximum(io.BytesIO(data), max_bytes=max_bytes)
    if info["version"] != 4:
        raise ValueError("only v4 totals supported")
    reader = MaximumRangeReader(memoryview(data)[5:-4], decision_budget=256)
    notes = validate_v4_total(BigIntegerReader(10).read(reader, 0xC0))
    cells = IntegerReader(10).read(reader, 0xC2)
    if cells > notes or bool(cells) != bool(notes):
        raise ValueError("inconsistent declared totals")
    return dict(info, declared_notes=notes, declared_cells=cells)
