"""Independent GHX1 structural validator; does not import the reference codec."""
import argparse
import bz2
from decimal import Decimal
import hashlib
import json
import lzma
import os
import struct
import zlib


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_exact(f, n):
    data = f.read(n)
    require(len(data) == n, "unexpected EOF")
    return data


def pairs(items):
    result = {}
    for key, value in items:
        require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def invalid_constant(value):
    raise ValueError("nonfinite JSON value: " + value)


def load_json(data):
    return json.loads(data.decode("utf-8"), parse_float=Decimal,
                      object_pairs_hook=pairs, parse_constant=invalid_constant)


def decode(codec, data, n):
    if codec == 0:
        result = data
    elif codec == 1:
        stream = zlib.decompressobj()
        result = stream.decompress(data, n + 1)
        require(stream.eof and not stream.unused_data and not stream.unconsumed_tail,
                "invalid zlib stream")
    elif codec in (2, 3):
        stream = (bz2.BZ2Decompressor() if codec == 2 else
                  lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=128 * 1024**2))
        result = stream.decompress(data, max_length=n + 1)
        require(stream.eof and not stream.unused_data, "invalid compressed stream")
    else:
        raise ValueError("unknown codec")
    require(len(result) == n, "wrong decoded size")
    return result


def validate(path, max_notes=10_000_000):
    require(type(max_notes) is int and max_notes >= 0, "invalid note budget")
    with open(path, "rb") as f:
        require(read_exact(f, 8) == b"GHX1\x01\x00\x00\x00", "unsupported header")
        size = f.seek(0, os.SEEK_END)
        require(size >= 60, "truncated archive")
        f.seek(size - 52)
        tag, offset, length, checksum = struct.unpack("<4sQQ32s", read_exact(f, 52))
        require(tag == b"GHXE" and 8 <= offset and 0 < length <= 64 * 1024**2
                and offset + length + 52 == size, "bad footer")
        f.seek(offset)
        metadata = read_exact(f, length)
        require(hashlib.sha256(metadata).digest() == checksum, "manifest hash mismatch")
        manifest = load_json(metadata)
        require(isinstance(manifest, dict) and set(manifest) == {"chart", "notes", "blocks"},
                "bad manifest")
        chart = manifest["chart"]
        require(isinstance(chart, dict) and isinstance(chart.get("song"), dict),
                "bad chart skeleton")
        sections = chart["song"].get("notes")
        require(isinstance(sections, list), "bad sections")
        require(all(isinstance(x, dict) and ("sectionNotes" not in x or x["sectionNotes"] == [])
                    for x in sections), "bad section skeleton")
        expected, index = manifest["notes"], manifest["blocks"]
        require(type(expected) is int and 0 <= expected <= max_notes, "note budget exceeded")
        require(isinstance(index, list), "bad index")
        physical, previous, total = 8, -1, 0
        for position in index:
            require(type(position) is int and position == physical and physical + 52 <= offset,
                    "invalid block offset")
            f.seek(physical)
            header = read_exact(f, 52)
            require(header[:4] == b"BLK1" and header[5:8] == b"\0\0\0", "bad block header")
            count, raw_size, packed_size = struct.unpack_from("<III", header, 8)
            require(0 < raw_size <= 8 * 1024**2 and 0 < packed_size <= 8 * 1024**2
                    and 0 < count <= raw_size // 8
                    and physical + 52 + packed_size <= offset, "bad block sizes")
            payload = decode(header[4], read_exact(f, packed_size), raw_size)
            require(hashlib.sha256(payload).digest() == header[20:52], "block hash mismatch")
            cursor, found = 0, 0
            # Count physical decoded records to the end of the block, not by
            # iterating the declared block count.
            while cursor < len(payload):
                require(cursor + 8 <= len(payload), "truncated record header")
                section, n = struct.unpack_from("<II", payload, cursor)
                cursor += 8
                require(0 < n <= 1024**2 and cursor + n <= len(payload)
                        and previous <= section < len(sections)
                        and "sectionNotes" in sections[section], "invalid record")
                note = load_json(payload[cursor:cursor + n])
                require(isinstance(note, list) and len(note) >= 3
                        and type(note[0]) in (int, Decimal) and type(note[1]) is int
                        and type(note[2]) in (int, Decimal), "invalid note array")
                cursor += n
                previous = section
                found += 1
                total += 1
                require(total <= max_notes and total <= expected, "note budget/count exceeded")
            require(found == count, "declared block count differs from actual records")
            physical += 52 + packed_size
        require(physical == offset and total == expected, "final layout or count mismatch")
        return {"actual_notes": total, "blocks": len(index), "valid": True}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("chart")
    p.add_argument("--max-notes", type=int, default=10_000_000)
    args = p.parse_args()
    try:
        print(json.dumps(validate(args.chart, args.max_notes)))
    except (ValueError, OSError, zlib.error, lzma.LZMAError, RecursionError, EOFError) as exc:
        p.exit(1, "Invalid GHX: " + str(exc) + "\n")
