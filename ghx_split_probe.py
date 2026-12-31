"""Inspect raw GHXB v3/v4 envelopes without decoding notes.

Wire reference: God's Hand commit 1c239465bc497c93165ed620b3c09d9b24672093.
CRC checks transport integrity only, not note conformance.
"""
import argparse
import json
import struct
import zlib

MAX_BYTES = 1 << 31

def inspect_maximum(stream, *, max_bytes=MAX_BYTES):
    if not 10 <= max_bytes <= MAX_BYTES:
        raise ValueError("invalid byte budget")
    header = stream.read(5)
    if len(header) != 5 or header[:4] != b"GHXB":
        raise ValueError("not a GHXB envelope")
    version = header[4]
    if version not in (3, 4):
        raise ValueError("unsupported Maximum version")
    crc = zlib.crc32(header)
    size = 5
    tail = b""
    while True:
        chunk = stream.read(min(65536, max_bytes - size + 1))
        if not chunk:
            break
        size += len(chunk)
        if size > max_bytes:
            raise ValueError("byte budget exceeded")
        data = tail + chunk
        crc = zlib.crc32(data[:-4], crc)
        tail = data[-4:]
    if size < 10 or len(tail) != 4:
        raise ValueError("truncated Maximum envelope")
    if crc != struct.unpack("<I", tail)[0]:
        raise ValueError("CRC mismatch")
    return {"version": version, "bytes": size, "payload_bytes": size - 9,
            "crc_valid": True, "notes_verified": False,
            "legacy_count_encoding": version == 3}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path")
    parser.add_argument("--max-bytes", type=int, default=MAX_BYTES)
    args = parser.parse_args()
    try:
        with open(args.path, "rb") as stream:
            result = inspect_maximum(stream, max_bytes=args.max_bytes)
    except (OSError, ValueError) as exc:
        parser.exit(1, str(exc) + "\n")
    print(json.dumps(result, sort_keys=True))

if __name__ == "__main__":
    main()
