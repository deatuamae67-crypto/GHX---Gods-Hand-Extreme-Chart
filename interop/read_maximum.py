"""Cross-check trusted GHXB v4 files against a locally built engine adapter."""
import argparse
import json
from pathlib import Path
import subprocess
import zipfile

from ghx_split_header import read_declared_totals

LIMIT = 64 << 20


def load(path):
    if not zipfile.is_zipfile(path):
        with open(path, "rb") as stream:
            return stream.read(LIMIT + 1)
    with zipfile.ZipFile(path) as archive:
        members = [x for x in archive.infolist() if x.filename == "notes.bin"]
        if len(members) != 1 or members[0].file_size > LIMIT:
            raise ValueError("expected one bounded notes.bin")
        with archive.open(members[0]) as stream:
            return stream.read(LIMIT + 1)


def arrays(raw):
    sections = json.loads(raw)
    if type(sections) is not list:
        raise ValueError("invalid sections")
    count = 0
    for section in sections:
        notes = section.get("sectionNotes") if isinstance(section, dict) else None
        if not isinstance(notes, list) or not notes:
            continue
        first = notes[0]
        if isinstance(first, dict) and set(first) == {"__gh_stream"}:
            index = first["__gh_stream"]
            if type(index) not in (int, float) or index != count:
                raise ValueError("out-of-order section marker")
            count += 1
    return count


def inspect(data, executable, *, max_notes=1 << 44, timeout=90):
    if type(max_notes) is not int or not 1 <= max_notes < 2**64:
        raise ValueError("invalid native note budget")
    if type(timeout) is not int or not 1 <= timeout <= 3600:
        raise ValueError("invalid native timeout")
    info = read_declared_totals(data, max_bytes=LIMIT)
    if info["declared_notes"] > max_notes:
        raise ValueError("native note budget exceeded")
    payload = data[5:-4]

    def run(arg):
        return subprocess.check_output([str(Path(executable).resolve()), arg, str(max_notes)],
                                       input=payload, timeout=timeout)

    count = arrays(run("sections"))
    total, cells, rows, singles, extra, largest = map(int, run(str(count)).split())
    if (total, cells) != (info["declared_notes"], info["declared_cells"]):
        raise ValueError("native and Python totals disagree")
    first = total - extra * (1 << 20)
    if not (0 <= singles <= cells and 0 <= rows <= cells and bool(rows) == bool(cells)
            and 0 <= largest <= total and largest * cells >= total and extra >= 0
            and 2*cells - singles <= total and cells <= first <= cells * (1 << 20)):
        raise ValueError("invalid native cell summary")
    return dict(info, arrays=count, rows=rows, native_cells_checked=cells,
                single_note_cells=singles, stacked_cells=cells-singles,
                continuation_blocks=extra, largest_cell=largest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable")
    parser.add_argument("chart")
    parser.add_argument("--max-notes", type=int, default=1 << 44)
    parser.add_argument("--timeout", type=int, default=90)
    args = parser.parse_args()
    print(json.dumps(inspect(load(args.chart), args.executable,
                             max_notes=args.max_notes, timeout=args.timeout)))
