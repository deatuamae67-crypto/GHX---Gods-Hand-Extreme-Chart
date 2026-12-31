"""Run python -m interop.check_maximum /path/to/engine/src with C++20."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile
import zlib
import zipfile

from interop.read_maximum import inspect, load
from ghx_split_header import write_declared_totals
from ghx_split_range import MaximumRangeWriter


def check(src):
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / ("reference.exe" if os.name == "nt" else "reference")
        reader = Path(tmp) / ("read.exe" if os.name == "nt" else "read")
        compiler = os.environ.get("CXX", "c++")
        flags = [compiler, "-std=c++20", "-O2", "-I", src]
        objects = []
        for name in ("ghx_cm", "count"):
            obj = Path(tmp) / (name + ".o")
            subprocess.run([*flags, "-c", src / (name + ".cpp"), "-o", obj],
                           check=True, timeout=180)
            objects.append(obj)
        for name, output in (("read_maximum.cpp", reader), ("maximum_reference.cpp", exe)):
            subprocess.run([*flags, Path(__file__).with_name(name), *objects, "-o", output],
                           check=True, timeout=180)
        lines = subprocess.check_output([exe], text=True, timeout=90).splitlines()
        verify(lines, reader)


def verify(lines, reader):
    if len(lines) != 7:
        raise ValueError("incomplete reference output")
    block = 1 << 20
    expected = [(n, 1, 1, 1) for n in (1, block-1, block, block+1, 3*block+7, 65536*block)]
    expected.append((5*block+12, 7, 3, 3))
    for line, dimensions in zip(lines, expected):
        *counts, hex_data = line.split()
        if tuple(map(int, counts)) != dimensions:
            raise ValueError("unexpected fixture dimensions")
        size, cells, rows, arrays = dimensions
        payload = bytes.fromhex(hex_data)
        raw = b"GHXB\x04" + payload
        envelope = raw + zlib.crc32(raw).to_bytes(4, "little")
        info = inspect(envelope, reader)
        if (info["rows"], info["arrays"]) != (rows, arrays) or info["notes_verified"]:
            raise ValueError("invalid row summary")
        expected_stats = ((2, 5, 3, 2*block+3) if cells > 1 else
                          (int(size == 1), int(size > 1), (size-1)//block, size))
        fields = ("single_note_cells", "stacked_cells", "continuation_blocks", "largest_cell")
        if tuple(info[key] for key in fields) != expected_stats:
            raise ValueError("cell statistics mismatch")
        if cells > 1:
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "fixture.ghx"
                for method in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                    with zipfile.ZipFile(path, "w", method) as archive:
                        archive.writestr("notes.bin", envelope)
                    if inspect(load(path), reader) != info:
                        raise ValueError("ZIP summary mismatch")
            bad = raw + bytes(8)
            try:
                inspect(bad + zlib.crc32(bad).to_bytes(4, "little"), reader)
            except subprocess.CalledProcessError as error:
                if error.returncode != 1 or error.cmd[1] != str(arrays):
                    raise
            else:
                raise ValueError("trailing data accepted")
        if (info["declared_notes"], info["declared_cells"]) != (size, cells):
            raise ValueError(f"reader mismatch for {size}")
        writer = MaximumRangeWriter(decision_budget=256)
        write_declared_totals(writer, size, cells)
        # Exclude artificial termination: in the real stream metadata follows.
        prefix = writer.finish()[:-1]
        if not prefix or not payload.startswith(prefix):
            raise ValueError(f"writer mismatch for {size}")
        print(size, len(payload), len(prefix))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    check(parser.parse_args().src.resolve())
