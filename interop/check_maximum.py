"""Run python -m interop.check_maximum /path/to/engine/src with C++20."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile
import zlib

from interop.read_maximum import inspect
from ghx_split_header import write_declared_totals
from ghx_split_range import MaximumRangeWriter


def check(src):
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / ("reference.exe" if os.name == "nt" else "reference")
        reader = Path(tmp) / ("read.exe" if os.name == "nt" else "read")
        subprocess.run([os.environ.get("CXX", "c++"), "-std=c++20", "-O2",
                        "-I", src, Path(__file__).with_name("read_maximum.cpp"),
                        src / "ghx_cm.cpp", src / "count.cpp", "-o", reader],
                       check=True, timeout=180)
        subprocess.run([os.environ.get("CXX", "c++"), "-std=c++20", "-O2",
                        "-I", src, Path(__file__).with_name("maximum_reference.cpp"),
                        src / "ghx_cm.cpp", src / "count.cpp", "-o", exe],
                       check=True, timeout=180)
        lines = subprocess.check_output([exe], text=True, timeout=90).splitlines()
        verify(lines, reader)


def verify(lines, reader):
    if len(lines) != 6:
        raise ValueError("incomplete reference output")
    for line in lines:
        size, hex_data = line.split()
        size = int(size)
        payload = bytes.fromhex(hex_data)
        raw = b"GHXB\x04" + payload
        info = inspect(raw + zlib.crc32(raw).to_bytes(4, "little"), reader)
        if (info["declared_notes"], info["declared_cells"]) != (size, 1):
            raise ValueError(f"reader mismatch for {size}")
        writer = MaximumRangeWriter(decision_budget=256)
        write_declared_totals(writer, size, 1)
        # Exclude artificial termination: in the real stream metadata follows.
        prefix = writer.finish()[:-1]
        if not prefix or not payload.startswith(prefix):
            raise ValueError(f"writer mismatch for {size}")
        print(size, len(payload), len(prefix))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    check(parser.parse_args().src.resolve())
