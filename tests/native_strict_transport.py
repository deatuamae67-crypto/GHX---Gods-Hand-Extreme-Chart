"""GHXS v10 transport binding, ordinary codec parity and output isolation."""
import hashlib
import io
from pathlib import Path
import random
import subprocess
import sys
import tempfile

import zstandard as zstd

import audit_explicit_ordinal as audit
import compact_global_ordinal_research as compact
import extended_explicit_id_research as codecs
import strict_envelope_research as envelope
import strict_metadata_research as metadata
import strict_storage_research as storage


def zframe(data, **options):
    return zstd.ZstdCompressor(write_checksum=True, **options).compress(data)


def bound(flags, body, payload):
    prefix = b"GHXS\x0a" + bytes([flags])
    return prefix + hashlib.sha256(prefix + hashlib.sha256(body).digest()).digest() + payload


def transcript(body, paired):
    """Expand a known-good reference projection for bytewise native comparison."""
    stream, output = io.BytesIO(body), io.BytesIO()
    size = compact.read_var(stream.read)
    chart = metadata.decode(envelope.decode(stream.read(size), 8 << 20), 8 << 20)
    total, blocks = compact.read_var(stream.read), compact.read_var(stream.read)
    first, frames = 0, []
    for index in range(blocks):
        frame = stream.read() if index + 1 == blocks else stream.read(compact.read_var(stream.read))
        dense = int(bool(frame[0] & 64))
        expanded = envelope.expand(frame, paired=paired)
        rows, raw, _ = storage._frame_fields(expanded)
        output.write(f"{index} {first} {rows} {raw} {dense} {len(expanded)}\n".encode())
        output.write(expanded)
        frames.append(frame)
        first += rows
    assert first == total and not stream.read(1)
    output.write(f"{total} {blocks} {len(chart)}\n".encode())
    output.write(chart)
    return output.getvalue(), chart, frames


def main(binary):
    count = accepted = 0
    projections = projection_ok = 0

    def compare(wire, expected=None, *, budget=8 << 20, input_limit=None, error=b"", limits=None):
        nonlocal count, accepted
        args = [binary, str(len(wire) if input_limit is None else input_limit), str(budget)]
        if limits is not None:
            args.extend(map(str, limits))
        result = subprocess.run(args, input=wire, capture_output=True, timeout=30)
        if expected is None:
            ok = (result.returncode == 1 and not result.stdout and result.stderr
                  and error in result.stderr)
        else:
            ok = result.returncode == 0 and result.stdout == expected and not result.stderr
            accepted += 1
        if not ok:
            raise AssertionError((count, args, wire[:6], len(wire), result.returncode,
                                  result.stderr[:160], len(result.stdout)))
        count += 1

    def check_projection(wire, expected=None, *, notes=1027, blocks=1027,
                         chart_bytes=8 << 20, nodes=100000):
        nonlocal projections, projection_ok
        compare(wire, expected, limits=(notes, blocks, chart_bytes, nodes))
        projections += 1
        projection_ok += int(expected is not None)

    def packet_for(body):
        return bound(0, body, zframe(body))

    def prefix(chart):
        data = envelope.encode(metadata.encode(chart))
        return compact.varint(len(data)) + data

    # Valid SHA-256 bindings for malformed projections must still be rejected.
    root = prefix(b"{}")
    empty = root + b"\x00\x00"
    check_projection(packet_for(empty), transcript(empty, False)[0], notes=0, blocks=0)
    for chart in (b"[]", b"{", b'{"a":1,"a":2}', b'{"x":"\xff"}'):
        check_projection(packet_for(prefix(chart) + b"\x00\x00"))
    for tail in (b"\x00\x00x", b"\x01\x00", b"\x00\x01", b"\x80\x00\x00",
                 b"\xff"*9 + b"\x02\x00", b"\x01\x02" + b"\x01"*12,
                 b"\x01\x01" + b"\x36\x01\x09GHE5x",
                 b"\x01\x01" + b"\x37\x81\x00\x09GHE5x",
                 b"\x01\x01" + b"\x36\x01\x08GHE4x"):
        check_projection(packet_for(root + tail))
    check_projection(packet_for(prefix(b'{"a":1}') + b"\x00\x00"), nodes=1)
    check_projection(packet_for(b"\x00\x00\x00\x00"))
    check_projection(packet_for(b"\x82\x00{}\x00\x00"))

    # Compare every outer mode in both arrangements. The inner Zstandard
    # frame is deliberately stored with level -131072, leaving compressible
    # literals for the one-megabyte outer encoders.
    modes = set()
    body = (b'{"metadata":[214,345]}' * 4096) + bytes(range(256))
    for layered in (False, True):
        raw = zframe(body, level=-131072) if layered else body
        for mode in metadata.OUTER_MODES:
            flags = (mode << 5) | 0x36 | (8 if layered else 0)
            if mode:
                packed = codecs.encode_single(mode, raw)
                assert len(packed) <= len(raw)
                payload = compact.varint(len(raw)) + packed
                assert metadata.read_outer(io.BytesIO(packed), mode, len(raw), len(raw), 4) == raw
            else:
                payload = zframe(raw)
            wire = bound(flags, body, payload)
            compare(wire, body, budget=max(len(body), len(raw)))
            modes.add((mode, layered))
            compare(wire, input_limit=len(wire)-1)
            compare(wire, budget=len(body)-1)
            compare(wire[:-1])
            compare(wire + b"x")
            compare(wire[:5] + bytes([flags ^ 4]) + wire[6:], error=b"body binding")
            compare(wire[:37] + bytes([wire[37] ^ 1]) + wire[38:], error=b"body binding")
            if mode:
                for size in (0, len(raw)-1, len(raw)+1, (1 << 20)+1):
                    compare(bound(flags, body, compact.varint(size) + packed))
                size = compact.varint(len(raw))
                compare(bound(flags, body, size[:-1] + bytes([size[-1] | 128, 0]) + packed))
        if layered:
            compare(bound(8, body, zframe(raw + b"x")))
            compare(bound(8, body, zframe(zframe(body) * 2)))
            compare(bound(8, body, zframe(b"X" * ((1 << 20) + 1))))
    assert len(modes) == 8

    rng = random.Random(1903)
    for n in (4, 65535, 65536, 65537, 131072, 2097153):
        data = rng.randbytes(n)
        packet = bound(0, data, zframe(data))
        compare(packet, data, budget=n)
        compare(packet, budget=n-1)
        compare(packet, input_limit=37)
        compare(packet + b"x", input_limit=len(packet))
        compare(packet[:6] + b"\x00"*32 + packet[38:], error=b"body binding")
        # A valid stream and checksum for a different body must still fail.
        changed = data[:-1] + bytes([data[-1] ^ 1])
        compare(packet[:38] + zframe(changed), error=b"body binding")
        compare(packet, data, budget=n, input_limit=len(packet)+1)
    for damaged in (zstd.ZstdCompressor().compress(body), zframe(body, write_content_size=False),
                    zframe(body) * 2, zframe(body)[:-4] + bytes(4), b"", b"bad frame"):
        compare(bound(0, body, damaged))
    for size in (0, 1, 2, 3):
        compare(bound(0, bytes(size), zframe(bytes(size))))
    for bad in (b"", b"GHXS\x09" + bytes(40), b"GHXS\x0a\x03" + bytes(40),
                b"GHXS\x0a\x40" + bytes(32) + b"\x80"*12):
        compare(bad)

    # Real explicit frames. The reference independently reopens each file,
    # restores GHXO and matches every original JSON array before the native
    # transport test compares the exact still-filtered projection bytes.
    archives = 0
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        src, packed, replay = folder/"song.json", folder/"base.ghxs", folder/"v10.ghxs"
        notes = [b"[%d.00,%d,0]" % (i//2, (i//2)%4) for i in range(1027)]
        src.write_bytes(b'{"song":{"song":"S\xc3\xa3o","bpm":120,"notes":[{"sectionNotes":[' +
                        b",".join(notes) + b']}]}}')
        storage.build(src, packed, len(notes), align_rows=256, packing="columns-literal")
        with storage.open_view(packed, len(notes)) as base:
            for fmt in (4, 5, 7, 8, 9, 10):
                for ranked in (False, True):
                    out = io.BytesIO()
                    storage._project(base.reader, out, fmt, ranked, tokens=True,
                                     slim=True, dense=fmt >= 9)
                    projection = out.getvalue()
                    flags = (compact.STRIDES.index(base.stride) | (4 * ranked)
                             | (8 * (fmt in storage._LAYERED)) | (16 * (fmt >= 7))
                             | (32 * (fmt >= 9)))
                    raw = zframe(projection) if flags & 8 else projection
                    wire = bound(flags, projection, zframe(raw))
                    replay.write_bytes(wire)
                    with storage.open_view(replay, len(notes)) as view:
                        proof = audit.check_occurrences(view, src, len(notes), raw_notes=True)
                        assert proof["source_match"] and proof["explicit_occurrences"] == len(notes)
                    compare(wire, projection)
                    reference, chart, frames = transcript(projection, fmt >= 9)
                    check_projection(wire, reference, blocks=len(frames), chart_bytes=len(chart))
                    check_projection(wire, notes=len(notes)-1)
                    check_projection(wire, blocks=len(frames)-1)
                    check_projection(wire, chart_bytes=len(chart)-1)
                    if fmt == 4 and not ranked:
                        # Two independently framed copies exercise the implicit
                        # final extent even if the builder emits just one block.
                        first = frames[0]
                        rows, _, _ = storage._frame_fields(envelope.expand(first))
                        head = prefix(chart) + compact.varint(rows*2) + b"\x02"
                        pair = head + compact.varint(len(first)) + first + first
                        check_projection(packet_for(pair), transcript(pair, False)[0], notes=rows*2)
                        for second in (b"\xff"*8, b"\x36\x01\x09GHE5x", b"\x00"*16):
                            body = head + compact.varint(len(first)) + first + second
                            check_projection(packet_for(body), notes=rows*2)
                        for declared in (0, 3, 1 << 26):
                            body = head + compact.varint(declared) + first + first
                            check_projection(packet_for(body), notes=rows*2)
                        for diff in (-1, 1):
                            body = (prefix(chart) + compact.varint(rows*2 + diff) + b"\x02" +
                                    compact.varint(len(first)) + first + first)
                            check_projection(packet_for(body), notes=rows*2 + 1)
                    archives += 1
    print(f"{projections} projection cases, {projection_ok} exact transcripts, "
          f"{projections-projection_ok} clean refusals")
    count -= projections
    accepted -= projection_ok
    print(f"{count} transport cases, {accepted} exact bodies, {count-accepted} clean refusals, "
          f"{archives} source-verified GHXS v10 archives")


if __name__ == "__main__":
    main(sys.argv[1])
