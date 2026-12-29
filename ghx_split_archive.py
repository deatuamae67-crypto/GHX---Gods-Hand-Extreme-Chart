"""Inspect declared Maximum totals without extracting ZIP members to disk."""
import argparse
import json
import zipfile
from ghx_split_header import read_declared_totals

def inspect_archive(path, *, max_bytes=64 << 20):
    if not 10 <= max_bytes <= 1 << 31:
        raise ValueError("invalid byte budget")
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            members = [m for m in archive.infolist() if m.filename == "notes.bin"]
            if len(members) != 1:
                raise ValueError("expected exactly one root notes.bin")
            member = members[0]
            if member.file_size > max_bytes or member.flag_bits & 1:
                raise ValueError("member exceeds budget or is encrypted")
            with archive.open(member) as stream:
                data = stream.read(max_bytes + 1)
            if len(data) != member.file_size or len(data) > max_bytes:
                raise ValueError("invalid member size")
        result = read_declared_totals(data, max_bytes=max_bytes)
        return dict(result, container="zip")
    with open(path, "rb") as stream:
        data = stream.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError("byte budget exceeded")
    return dict(read_declared_totals(data, max_bytes=max_bytes), container="raw")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path")
    parser.add_argument("--max-bytes", type=int, default=64 << 20)
    args = parser.parse_args()
    try:
        result = inspect_archive(args.path, max_bytes=args.max_bytes)
    except (OSError, ValueError, zipfile.BadZipFile, RuntimeError) as exc:
        parser.exit(1, str(exc) + "\n")
    print(json.dumps(result, sort_keys=True))

if __name__ == "__main__":
    main()
