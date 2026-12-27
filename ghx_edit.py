"""Edit explicit GHX records by original zero-based ordinal, without JSON extraction."""
import argparse
import hashlib
import json
import lzma
import os
from pathlib import Path
import tempfile
import zlib

import ghx
import ghx_index
import validate_ghx

MAX_PLAN = 8 << 20
MAX_OPS = 100_000


def load_plan(path):
    with open(path, "rb") as f:
        raw = f.read(MAX_PLAN + 1)
    if len(raw) > MAX_PLAN:
        ghx.fail("edit plan exceeds 8 MiB")
    return ghx.decode_json(raw)


def raw_block(reader, index, decoder=ghx.decompress):
    start = reader.offsets[index]
    end = reader.offsets[index+1] if index+1 < len(reader.offsets) else reader.end
    reader.file.seek(start)
    header = ghx.exact_read(reader.file, ghx.BLOCK.size)
    magic, codec, reserved, count, size, stored, checksum = ghx.BLOCK.unpack(header)
    if (magic != b"BLK1" or reserved != b"\0"*3 or
            not 0 < size <= ghx.MAX_BLOCK or not 0 < stored <= ghx.MAX_BLOCK or
            not 0 < count <= size//ghx.RECORD.size or
            start+ghx.BLOCK.size+stored != end):
        ghx.fail("invalid block framing")
    payload = ghx.exact_read(reader.file, stored)
    raw = decoder(codec, payload, size)
    if len(raw) != size or ghx.digest(raw) != checksum:
        ghx.fail("block checksum mismatch")
    return header+payload, raw, count


def rows(raw, sections):
    p = 0
    while p < len(raw):
        start = p
        if p+ghx.RECORD.size > len(raw):
            ghx.fail("truncated note header")
        section, n = ghx.RECORD.unpack_from(raw, p)
        p += ghx.RECORD.size
        if (not 0 < n <= ghx.MAX_NOTE or n > len(raw)-p or
                section >= len(sections) or "sectionNotes" not in sections[section]):
            ghx.fail("invalid note record")
        note = ghx.decode_json(raw[p:p+n])
        ghx.validate_note(note)
        p += n
        yield section, note, raw[start:p]


def compile_plan(plan, total, sections):
    if (type(plan) is not dict or set(plan) != {"operations"} or
            type(plan["operations"]) is not list or len(plan["operations"]) > MAX_OPS):
        ghx.fail("invalid edit plan")
    inserts, changes = {}, {}
    encoded_size = 0
    for op in plan["operations"]:
        if type(op) is not dict or op.get("op") not in ("insert", "delete", "replace"):
            ghx.fail("unknown edit operation")
        kind = op["op"]
        index = op.get("index")
        if type(index) is not int or not 0 <= index <= total or (kind != "insert" and index == total):
            ghx.fail("ordinal outside source chart")
        if kind == "delete":
            if set(op) != {"op", "index"}:
                ghx.fail("invalid delete operation")
            record = None
        else:
            if set(op) != {"op", "index", "section", "note"}:
                ghx.fail("invalid insert or replacement")
            section, note = op["section"], op["note"]
            if (type(section) is not int or not 0 <= section < min(len(sections), 2**32)
                    or "sectionNotes" not in sections[section]):
                ghx.fail("invalid destination section")
            ghx.validate_note(note)
            payload = ghx.encode_json(note).encode("utf-8")
            if not 0 < len(payload) <= ghx.MAX_NOTE:
                ghx.fail("note exceeds record limit")
            record = ghx.RECORD.pack(section, len(payload))+payload
            encoded_size += len(record)
            if encoded_size > MAX_PLAN:
                ghx.fail("encoded edits exceed 8 MiB")
        if kind == "insert":
            inserts.setdefault(index, []).append(record)
        else:
            if index in changes:
                ghx.fail("multiple destructive edits to the same original note")
            changes[index] = record
    return inserts, changes


def edit(source, destination, plan, profile="auto", block_size=1<<20,
         max_notes=ghx.DEFAULT_LIMIT, compressed_manifest=None):
    """Produce a new archive; unchanged compressed blocks are copied verbatim."""
    if compressed_manifest is None:
        compressed_manifest = profile in ghx.AUTOMATIC_LAYOUT
    if profile not in ghx.PROFILES or type(block_size) is not int or not 1 <= block_size <= ghx.MAX_BLOCK:
        ghx.fail("invalid compression settings")
    if type(max_notes) is not int or max_notes < 0:
        ghx.fail("invalid note budget")
    ghx.distinct(source, destination)
    dest = Path(destination)
    if dest.exists() or dest.is_symlink():
        ghx.fail("destination already exists")
    with ghx.Reader(source) as reader:
        if reader.total > max_notes:
            ghx.fail("source exceeds note budget")
        inserts, changes = compile_plan(plan, reader.total, reader.sections)
        expected = reader.total+sum(map(len, inserts.values()))-sum(v is None for v in changes.values())
        if expected > max_notes:
            ghx.fail("edited chart exceeds note budget")
        with tempfile.TemporaryDirectory(prefix=".ghx-edit-", dir=dest.parent) as tmp:
            candidate = Path(tmp)/"candidate.ghx"
            offsets, temporal = [], []
            copied = rewritten = new_blocks = source_count = output_count = 0
            source_previous = output_previous = -1
            expected_hash = hashlib.sha256()
            with candidate.open("wb") as out:
                out.write(ghx.HEADER.pack(b"GHX1", reader.revision))

                def publish(raw, count, packed=None, entry=None):
                    nonlocal new_blocks, output_count, output_previous
                    actual = 0
                    bounds = ghx_index.Bounds() if reader.revision == 2 and entry is None else None
                    for section, note, record in rows(raw, reader.sections):
                        if section < output_previous or output_count >= expected:
                            ghx.fail("edited section order or note count mismatch")
                        output_previous = section
                        output_count += 1
                        actual += 1
                        if bounds is not None:
                            bounds.add(note)
                    if actual != count:
                        ghx.fail("edited block count mismatch")
                    expected_hash.update(raw)
                    offsets.append(out.tell())
                    if packed is None:
                        # Some valid archives preserve noncanonical JSON whitespace.
                        # Byte-only compression is the lossless fallback for them.
                        try:
                            codec, payload = ghx.compress(raw, profile)
                            if ghx.decompress(codec, payload, len(raw)) != raw:
                                ghx.fail("noncanonical filtered roundtrip")
                        except ValueError:
                            codec, payload = ghx.compress(raw, "legacy-max")
                        if ghx.decompress(codec, payload, len(raw)) != raw:
                            ghx.fail("compression roundtrip failed")
                        packed = ghx.BLOCK.pack(b"BLK1", codec, b"\0"*3, count,
                                                len(raw), len(payload), ghx.digest(raw))+payload
                        new_blocks += 1
                    out.write(packed)
                    if reader.revision == 2:
                        temporal.append(entry if entry is not None else bounds.values())

                def write_records(records):
                    data = bytearray()
                    count = 0
                    for record in records:
                        if data and len(data)+len(record) > block_size:
                            publish(bytes(data), count)
                            data.clear()
                            count = 0
                        data.extend(record)
                        count += 1
                    if data:
                        publish(bytes(data), count)

                # Source block boundaries are retained except where an edit
                # changes records. Insertions at a boundary go to the next block.
                for i in range(len(reader.offsets)):
                    packed, raw, declared = raw_block(reader, i)
                    start = source_count
                    original = []
                    bounds = ghx_index.Bounds() if reader.revision == 2 else None
                    for section, note, record in rows(raw, reader.sections):
                        if section < source_previous or source_count >= reader.total:
                            ghx.fail("invalid source order or count")
                        source_previous = section
                        source_count += 1
                        original.append(record)
                        if bounds is not None:
                            bounds.add(note)
                    if len(original) != declared:
                        ghx.fail("source block count mismatch")
                    entry = None
                    if bounds is not None:
                        if (bounds.low, bounds.high, bounds.end) != reader.temporal[i]:
                            ghx.fail("source temporal index mismatch")
                        entry = reader.manifest["temporal"][i]
                    # Consume only explicitly requested operations at these ordinals.
                    touched = any(j in inserts or j in changes for j in range(start, source_count))
                    if not touched:
                        publish(raw, declared, packed, entry)
                        copied += 1
                        continue
                    rewritten += 1

                    def modified():
                        for j, record in enumerate(original, start):
                            yield from inserts.pop(j, ())
                            replacement = changes.pop(j, record)
                            if replacement is not None:
                                yield replacement
                    write_records(modified())

                if source_count != reader.total:
                    ghx.fail("source total differs from actual records")
                write_records(inserts.pop(source_count, ()))
                if inserts or changes or output_count != expected:
                    ghx.fail("unconsumed operations or edited count mismatch")
                meta = {"chart": reader.chart, "blocks": offsets, "notes": output_count}
                if reader.revision == 2:
                    meta["temporal"] = temporal
                encoded = ghx.encode_json(meta).encode("utf-8")
                if len(encoded) > ghx.manifest_budget():
                    ghx.fail("manifest exceeds limit")
                ghx.write_manifest(out,encoded,compressed_manifest,dictionary=profile in ghx.AUTOMATIC_LAYOUT)
                out.flush()
                os.fsync(out.fileno())
            # Independent structural validation, then independent decoding and
            # digest of the complete intended record stream before publication.
            if validate_ghx.validate(candidate, max_notes)["actual_notes"] != expected:
                ghx.fail("independent count mismatch")
            actual_hash = hashlib.sha256()
            with ghx.Reader(candidate) as result:
                for i in range(len(result.offsets)):
                    _, raw, _ = raw_block(result, i, validate_ghx.decode)
                    actual_hash.update(raw)
            if actual_hash.digest() != expected_hash.digest():
                ghx.fail("edited record sequence verification failed")
            os.link(candidate, dest)
    return {"actual_notes": expected, "source_notes": source_count,
            "copied_blocks": copied, "rewritten_source_blocks": rewritten,
            "new_blocks": new_blocks, "record_sha256": expected_hash.hexdigest(),
            "valid": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    parser.add_argument("destination")
    parser.add_argument("plan")
    parser.add_argument("--profile", choices=ghx.PROFILES, default="auto", help=argparse.SUPPRESS)
    parser.add_argument("--block-size", type=int, default=1<<20)
    parser.add_argument("--max-notes", type=int, default=ghx.DEFAULT_LIMIT)
    parser.add_argument("--compressed-manifest",action="store_true",default=None,help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        print(json.dumps(edit(args.source, args.destination, load_plan(args.plan),
                              args.profile, args.block_size, args.max_notes,args.compressed_manifest)))
    except (ValueError, OSError, zlib.error, lzma.LZMAError, RecursionError, EOFError) as exc:
        parser.exit(1, "GHX edit failed: "+str(exc)+"\n")


if __name__ == "__main__":
    main()
