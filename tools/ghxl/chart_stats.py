"""Report exact chart statistics without expanding repeated records."""
import argparse
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile

import iutk
import layered


def report(path):
    if path.suffix.lower() == '.bin':
        iutk.check(path.stat().st_size <= 32 << 20)
        data = path.read_bytes()
        rows = iutk.decode(data)
        fmt = f'FNC1 v{data[4]}'
        size = len(data)
        cells = len(rows)
    else:
        size = path.stat().st_size
        if path.suffix.lower() == '.zip':
            with ZipFile(path) as pack:
                entries = [e for e in pack.infolist() if e.filename.lower().endswith('-layered.ghx')]
                layered.require(len(entries) == 1)
                size = entries[0].file_size
        rows = ((t, lane, n) for _, t, lane, _, _, _, n in layered.read(path))
        fmt = 'GHXL0001'
        cells = None
    times, lanes = Counter(), Counter()
    for t, lane, n in rows:
        if n:
            times[t] += n
            lanes[lane] += n
        if len(times) > 1_000_000:
            raise ValueError('Too many distinct timestamps')
    total = sum(lanes.values())
    ticks = sorted(times)
    left = current = peak = 0
    start = None
    for t in ticks:
        current += times[t]
        while t - ticks[left] >= 1000:
            current -= times[ticks[left]]
            left += 1
        if current > peak:
            peak, start = current, ticks[left]
    return dict(file=path.name, format=fmt, chart_bytes=size, file_bytes=path.stat().st_size,
                cells=cells, notes=str(total), count_bits=total.bit_length(),
                peak_nps=str(peak), peak_start_ms=start, distinct_times=len(times),
                lanes={str(k): str(v) for k, v in sorted(lanes.items())},
                stored_bits_per_note=format(Decimal(size * 8) / total, '.10E') if total else None)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('charts', nargs='+', type=Path)
    args = parser.parse_args()
    print(json.dumps([report(p) for p in args.charts], indent=2))
