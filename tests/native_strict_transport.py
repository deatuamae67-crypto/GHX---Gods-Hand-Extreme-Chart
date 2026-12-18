"""GHXS v10 transport binding, ordinary codec parity and output isolation."""
import hashlib
import struct
import ghx
import io
from pathlib import Path
import random
import subprocess
import sys
import tempfile

import zstandard as zstd

import audit_explicit_ordinal as audit
from compact_explicit_directory_research import pack_offsets
from explicit_id_profile_research import pack_ids
import strict_columns_research as columns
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


def reference_ids(frame, dense, ranked):
    """Reference inversion of the ID stream, independent of dictionary restoration."""
    if frame[0] != 56:
        return b"0 0 0 0 0\n", b""
    rows, _, pos = storage._frame_fields(frame)
    mode, step = frame[pos+4:pos+6]
    pos += 6
    fields = []
    for _ in range(5):
        number, pos = columns.read_var(frame, pos)
        fields.append(number)
    keys, _, _, _, sn = fields
    stride, width = columns.STRIDES[step], max(1, (keys-1).bit_length())
    pages = (rows+stride-1)//stride
    offset_width = (sn-1).bit_length()
    table = frame[-sn-((pages-1)*offset_width+7)//8:-sn]
    offsets = int.from_bytes(table, "little")
    stream = frame[-sn:]
    if dense and not mode:
        stream = columns._gray(stream, rows, width, stride, True)
    stream = columns._planes(stream, rows, width, stride, True)
    packed = bytearray()
    start = 0
    for p in range(pages):
        end = sn if p+1 == pages else offsets & ((1 << offset_width)-1)
        offsets >>= offset_width
        n = min(stride, rows-p*stride)
        packed += codecs.unpack(stream[start], stream[start+1:end], (n*width+7)//8)
        start = end
    ranks = int(ranked and not mode and sn == pages+(rows*width+7)//8)
    return f"{keys} {width} {stride} {ranks} {len(packed)}\n".encode(), bytes(packed)


def fixture_ids(keys, ids, step=0, dense=False, compress=False):
    """Construct a GHE6 projection from actual note bytes and independent slots."""
    rows, stride = len(ids), columns.STRIDES[step]
    width = max(1, (keys-1).bit_length())
    notes = [b"[%d,0,0]" % i for i in range(keys)]
    records = [columns.U32.pack(len(v)+4) + bytes(4) + v for v in notes]
    dictionary = b"".join(records)
    raw = sum(len(records[i]) for i in ids)
    stream, offsets = bytearray(), []
    for first in range(0, rows, stride):
        if first:
            offsets.append(len(stream))
        packed = pack_ids(ids[first:first+stride], width)
        coded = codecs.encode_single(5, packed) if compress else packed
        stream += b"\x05" + coded if len(coded) < len(packed) else b"\x00" + packed
    prefix = b"\x38" + compact.varint(rows) + compact.varint(raw)
    fields = keys, rows, len(dictionary), len(dictionary), len(stream)
    payload = (b"GHE6" + bytes((0, step)) + b"".join(map(compact.varint, fields))
               + dictionary + pack_offsets(offsets, len(stream)) + stream)
    filtered = columns.transform(prefix + bytes(32) + payload, decimal_columns=dense,
                                 paired=dense, dense=dense)
    return envelope.shrink(prefix + filtered[len(prefix)+32:], dense=dense)


def transcript(body, paired, ranked=False):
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
        header, slots = reference_ids(expanded, dense, ranked)
        output.write(header)
        output.write(slots)
        frames.append(frame)
        first += rows
    assert first == total and not stream.read(1)
    output.write(f"{total} {blocks} {len(chart)}\n".encode())
    output.write(chart)
    return output.getvalue(), chart, frames


def main(binary):
    subprocess.run([binary, "triplets"], check=True, timeout=30)

    def records(packet, expected=None, mode="notes"):
        args = [binary, str(len(packet)), str(8 << 20), "1000000", "4096",
                str(8 << 20), "100000", mode]
        reply = subprocess.run(args, input=packet, capture_output=True, timeout=30)
        if expected is None:
            assert reply.returncode == 1 and not reply.stdout and reply.stderr, (args, reply.stderr[:200])
        else:
            assert reply.returncode == 0 and not reply.stderr, (args, reply.stderr[:200])
            if mode == "notes":
                assert reply.stdout == expected + hashlib.sha256(expected).digest()
            else:
                return reply.stdout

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
    # Compressed metadata and its expansion have independent limits.
    chart = b'{"song":{"notes":[]}}'
    body = prefix(chart) + b"\x00\x00"
    assert len(body) == 8 and len(chart) == 21
    packet = packet_for(body)
    compare(packet, transcript(body, False)[0], budget=len(body), limits=(0, 0, len(chart), 10))
    compare(packet, budget=len(body)-1, limits=(0, 0, len(chart), 10))
    compare(packet, budget=len(body), limits=(0, 0, len(chart)-1, 10))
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
        # Exercise all additional LZMA2 settings, including non-winners,
        # through both existing decoders with only mode and size available.
        size_prefix = compact.varint(len(raw))
        lzma2 = 0
        for mode, payload in metadata.alternatives(raw, extreme=True, allow_brotli=False):
            if mode != 4:
                continue
            assert payload.startswith(size_prefix)
            stream = io.BytesIO(payload[len(size_prefix):])
            assert metadata.read_outer(stream, mode, len(raw), len(raw), 4) == raw
            flags = (mode << 5) | 0x36 | (8 if layered else 0)
            compare(bound(flags, body, payload), body, budget=max(len(body), len(raw)))
            lzma2 += 1
        assert lzma2 >= 9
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

    for chart in (br'{"key":"\udc00"}', br'{"\udfff":0}', br'{"x":"\ud800\u0000"}'):
        check_projection(packet_for(prefix(chart) + b"\x00\x00"))
    for chart in (br'{"x":"\\uDC00"}', br'{"x":"\ud83c\udfb5"}'):
        body = prefix(chart) + b"\x00\x00"
        check_projection(packet_for(body), transcript(body, False)[0])

    # The native stream must reconstruct exactly the original fixed-width
    # slots, even across Gray carries, page boundaries and unaligned tails.
    id_cases = 0
    for keys in [1, 2] + [2**n+1 for n in range(1, 12)] + [4096]:
        width = max(1, (keys-1).bit_length())
        for dense in (False, True):
            step = (width-1) % len(columns.STRIDES)
            rows = max(columns.STRIDES[step]+1, keys+8) + (width % 7)
            ids = list(range(keys)) + [(i*47+i//5) % keys for i in range(rows-keys)]
            frame = fixture_ids(keys, ids, step, dense)
            body = root + compact.varint(rows) + b"\x01" + frame
            flags = 48 if dense else 0
            reference = transcript(body, dense)[0]
            assert reference.endswith(pack_ids(ids, width) + f"{rows} 1 2\n".encode() + b"{}")
            check_projection(bound(flags, body, zframe(body)), reference, notes=rows)
            id_cases += 1
    ids = [i % 3 for i in range(8195)]
    frame = fixture_ids(3, ids, 2, compress=True)
    body = root + compact.varint(len(ids)) + b"\x01" + frame
    reference = transcript(body, False)[0]
    assert reference.endswith(pack_ids(ids, 2) + b"8195 1 2\n{}")
    check_projection(packet_for(body), reference, notes=len(ids))
    # A transport-wide rank flag leaves already compressed slots in their
    # original order. Test both their ID transcript and the actual records.
    check_projection(bound(4, body, zframe(body)), reference, notes=len(ids))
    mixed = prefix(b'{"song":{"notes":[{"sectionNotes":[]}]}}') + compact.varint(len(ids)) + b"\x01" + frame
    records(bound(4, mixed, zframe(mixed)), b"".join(struct.pack("<II", 0, 7) + b"[%d,0,0]" % i for i in ids))
    id_cases += 1

    # Valid SHA-256, valid first frame, then a late ID or directory error.
    # No bytes from the first frame may reach the caller in any of these cases.
    valid = fixture_ids(3, [i % 3 for i in range(259)])
    head = root + compact.varint(518) + b"\x02" + compact.varint(len(valid)) + valid
    for offset, value in ((-1, valid[-1] | 0x30), (-1, valid[-1] | 0x80),
                          (-67, 1), (-68, 0), (-68, 66), (-68, valid[-68] | 0x80)):
        broken = bytearray(valid)
        broken[offset] = value
        check_projection(packet_for(head + broken))
    for ids in ([1, 0]*4, [0]*8):
        broken = fixture_ids(2, ids)
        check_projection(packet_for(root + b"\x08\x01" + broken))
    print(f"{id_cases} GHE6 ID streams matched original packed slots, widths 1..12")

    # Re-bind structurally damaged literal dictionaries, including a bad
    # last frame. Neither metadata nor any records may escape the first pass.
    chart_root = prefix(b'{"song":{"notes":[{"sectionNotes":[]}]}}')
    item = fixture_ids(1,[0])
    tail = item[-2:]
    head = chart_root + b"\x02\x02" + compact.varint(len(item)) + item
    for damaged in (item[:-3]+tail, item[:-2]+b"\0"+tail):
        check_projection(packet_for(head + damaged))
        records(packet_for(head + damaged))
        records(packet_for(head + damaged), mode="cache")
    good = packet_for(head + item)
    records(good, (struct.pack("<II", 0,7) + b"[0,0,0]") * 2)
    records(good, mode="small")
    records(good, mode="short-cache")
    for bad in (b"{}", b'{"song":{"notes":[]}}', b'{"song":{"notes":[{}]}}',
                b'{"song":{"notes":[{"sectionNotes":[[1,2,3]]}]}}'):
        records(packet_for(prefix(bad) + b"\x01\x01" + item))
    records(packet_for(prefix(b'{"song":{"notes":[]}}') + b"\x00\x00"), b"")

    # Real explicit frames. The reference independently reopens each file,
    # restores GHXO and matches every original JSON array before the native
    # transport test compares the exact still-filtered projection bytes.
    archives = 0
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        src, packed, replay = folder/"song.json", folder/"base.ghxs", folder/"v10.ghxs"
        notes = [b"[%d.00,%d,0]" % ((i//2*97) % 521, (i//2)%4) for i in range(1027)]
        notes[20:28] = [b"[ 101.200 , 9 ,0]", b"[3.14159265358979,3,0]",
                        b'[-7,1,1,"hold"]', b'[2e1,2,0]', b'[0,3,0.0005]',
                        b'[77,0,-0.0]', b'[1,4,0,"a,b"]', b'[999999,1,5e-2]']
        exact = b"".join(struct.pack("<II",0,len(raw))+raw for raw in notes)
        src.write_bytes(b'{"song":{"song":"S\xc3\xa3o","bpm":120,"notes":[{"sectionNotes":[' +
                        b",".join(notes) + b']}]}}')
        # Also exercise the actual desktop build path, independent of the
        # hand-built packets below. The C++ inverse must recover every byte.
        report = storage.build(src, packed, len(notes), align_rows=256, engine_v10=True)
        assert report["ghxs_version"] == 10 and report["outer_mode"] != 6
        records(packed.read_bytes(), exact)
        (folder/"engine.ghx").write_bytes(records(packed.read_bytes(), exact, mode="cache"))
        assert ghx.verify(folder/"engine.ghx", src) == len(notes)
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
                    records(wire, exact)
                    cache = folder/"restored.ghx"
                    cache.write_bytes(records(wire, exact, mode="cache"))
                    assert ghx.verify(cache,src) == len(notes)
                    compare(wire, projection)
                    reference, chart, frames = transcript(projection, fmt >= 9, ranked)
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
