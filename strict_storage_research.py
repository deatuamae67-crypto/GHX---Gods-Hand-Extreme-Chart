"""Lossless transport for verified individual-ID GHXO archives.

A .ghxo.zst stores a complete GHXO archive. GHXS v1 keeps the exact v6
prefix. GHXS v2 keeps its chart metadata and every physical note frame.
GHXS v3 filters literal components before compression. GHXS v4 also
recomputes block hashes from each ID at open. GHXS v5 adds a predictor
across literal dictionaries and two fixed compression layers. GHXS v6
binds the whole projection and regenerates the ordered digest from all
records. GHXS v7 also encodes exact decimal columns in literal dictionaries.
GHXS v8 tokenizes JSON field names and tries bounded alternative outer codecs.
GHXS v9 jointly encodes decimal precision and error for dictionary keys.
GHXS v10 shrinks GHE6 headers and chart syntax without altering a single ID.
Directory and locator bytes may change. All variants retain each explicit ID
and ordered record.
"""
import argparse
from array import array
from contextlib import ExitStack, contextmanager
import hashlib
import json
import os
from pathlib import Path
import tempfile
import zipfile

import compact_explicit_header_research as header
import compact_global_ordinal_research as compact
import embedded_ordinal_index_research as embedded
import explicit_id_audit_research as audit
import explicit_ordinal_research as explicit
import ghx
import ghx_paged as paged
import ordinal_index_research as old
import strict_columns_research as columns
import strict_metadata_research as metadata
import strict_envelope_research as envelope
import validate_ghx
import validate_paged

MAGIC = b'GHXS\x01'
FRAMES_MAGIC = b'GHXS\x02'
COLUMNS_MAGIC = b'GHXS\x03'
COMPACT_MAGIC = b'GHXS\x04'
LAYERED_MAGIC = b'GHXS\x05'
SINGLE_HASH_MAGIC = b'GHXS\x06'
DECIMAL_MAGIC = b'GHXS\x07'
METADATA_MAGIC = b'GHXS\x08'
PAIRED_MAGIC = b'GHXS\x09'
SLIM_MAGIC = b'GHXS\x0a'
MAGICS = (MAGIC, FRAMES_MAGIC, COLUMNS_MAGIC, COMPACT_MAGIC, LAYERED_MAGIC, SINGLE_HASH_MAGIC,
          DECIMAL_MAGIC, METADATA_MAGIC, PAIRED_MAGIC, SLIM_MAGIC)
# Internal projection selectors. Bit 3 distinguishes the two-layer variants.
_LAYERED_DECIMAL = 8
_PAIRED = 9
_LAYERED_PAIRED = 10
_LAYERED = (5, _LAYERED_DECIMAL, _LAYERED_PAIRED)
MAX_INNER_FRAME = 1 << 20
HEADER_BYTES = 70
SINGLE_HASH_HEADER_BYTES = 38
DIRECTORY_ROWS = 256
MAX_ARCHIVE_BYTES = 8 << 30
MAX_WINDOW_BYTES = 128 << 20
require = old.require


def _destination(source, destination):
    ghx.distinct(source, destination)
    dest = Path(destination)
    require(not dest.exists() and not dest.is_symlink(), 'destination exists')
    return dest


def _write_frame(source, out, length, level):
    import zstandard as zstd
    require(type(level) is int and 1 <= level <= 22, 'Zstandard compression level')
    codec = zstd.ZstdCompressor(level=level, write_checksum=True, write_content_size=True)
    source.seek(0)
    with codec.stream_writer(out, size=length, closefd=False) as writer:
        while length:
            chunk = ghx.exact_read(source, min(length, 1 << 20))
            writer.write(chunk)
            length -= len(chunk)


def _bounded_frame(source, out, length, level, limit):
    """Stop when the already emitted bytes, including any header, exceed the limit."""
    import zstandard as zstd
    encoder = zstd.ZstdCompressor(level=level, write_checksum=True).compressobj(size=length)
    source.seek(0)
    while length:
        chunk = ghx.exact_read(source, min(length, 128 << 10))
        length -= len(chunk)
        data = encoder.compress(chunk)
        if len(data) > limit - out.tell():
            return False
        out.write(data)
    tail = encoder.flush()
    if len(tail) > limit - out.tell():
        return False
    out.write(tail)
    return True


def _inner_frame(source, out, length, level):
    return _bounded_frame(source, out, length, level, MAX_INNER_FRAME)


def _aligned_inner(source, out, length, level, target):
    """Flush standard Zstd blocks near complete v10 frame boundaries.

    Only the encoder uses these cuts. The decoder still receives a single
    ordinary frame with content size and checksum. Do not retain an offset
    table proportional to the number of input blocks.
    """
    import zstandard as zstd
    require(target in (65536, 131072) and level in (19, 22), 'aligned inner settings')
    options = (dict(strategy=zstd.STRATEGY_BTOPT, window_log=23, target_length=4096) if level == 19
               else dict(target_length=8192))
    params = zstd.ZstdCompressionParameters.from_level(level, source_size=length, write_checksum=True,
                                                       **options)
    encoder = zstd.ZstdCompressor(compression_params=params).compressobj(size=length)

    def append(blob):
        if len(blob) > MAX_INNER_FRAME-out.tell():
            return False
        out.write(blob)
        return True

    def emit(start, end):
        source.seek(start)
        while start < end:
            data = ghx.exact_read(source, min(128 << 10, end-start))
            if not append(encoder.compress(data)):
                return False
            start += len(data)
        return True

    source.seek(0)
    chart = compact.read_var(source.read)
    source.seek(chart, 1)
    total = compact.read_var(source.read)
    blocks = compact.read_var(source.read)
    require(0 <= blocks <= total and blocks <= length-source.tell(), 'aligned projection count')
    start = 0
    for i in range(blocks):
        frame = source.tell()
        end = length
        if i+1 < blocks:
            size = compact.read_var(source.read)
            end = source.tell()+size
        require(frame < end <= length, 'aligned projection extent')
        if i and end-start > target and frame-start >= target//2:
            if not emit(start, frame) or not append(encoder.flush(zstd.COMPRESSOBJ_FLUSH_BLOCK)):
                return False
            start = frame
        source.seek(end)
    require(source.tell() == length, 'aligned projection termination')
    return emit(start, length) and append(encoder.flush())


def _read_frame(source, out, limit, minimum=60):
    """Stream one checksummed frame, enforcing both window and output budgets."""
    import zstandard as zstd
    start = source.tell()
    peek = source.read(18)
    require(peek[:4] == b'\x28\xb5\x2f\xfd', 'invalid Zstandard magic')
    params = zstd.get_frame_parameters(peek)
    size = params.content_size
    require(params.has_checksum and params.dict_id == 0 and params.window_size <= MAX_WINDOW_BYTES
            and size not in (zstd.CONTENTSIZE_UNKNOWN, zstd.CONTENTSIZE_ERROR)
            and minimum <= size <= limit, 'Zstandard header or expanded byte budget')
    source.seek(start)
    decoder = zstd.ZstdDecompressor().decompressobj()
    # Feed at most one standard block at a time. Even a very small input
    # containing many highly compressible blocks never expands in one call.
    head = ghx.exact_read(source, zstd.frame_header_size(peek))
    require(decoder.decompress(head) == b'', 'Zstandard frame header')
    sha = hashlib.sha256()
    total = 0
    while True:
        block = ghx.exact_read(source, 3)
        info = int.from_bytes(block, 'little')
        last, kind, n = info & 1, (info >> 1) & 3, info >> 3
        require(kind != 3 and n <= 128 << 10, 'Zstandard block extent')
        body = ghx.exact_read(source, (1 if kind == 1 else n) + (4 if last else 0))
        data = decoder.decompress(block + body)
        require(len(data) <= size - total, 'Zstandard expanded extent')
        out.write(data)
        sha.update(data)
        total += len(data)
        if last:
            break
    require(total == size and decoder.eof and not decoder.unused_data and not source.read(1),
            'trailing or incomplete Zstandard frame')
    return size, sha.digest()


def _frame_fields(frame):
    require(frame and frame[0] in (54, 55, 56), 'strict compact tag')
    rows, pos = columns.read_var(frame, 1)
    raw, pos = columns.read_var(frame, pos)
    require(0 < rows <= raw//9 and raw <= ghx.MAX_BLOCK and pos < len(frame), 'compact frame header')
    return rows, raw, pos


def _independent(frame, first, decimal):
    """Remove just the first-key carry, keeping the per-key values and all IDs."""
    _, _, pos = _frame_fields(frame)
    pos += 32
    if frame[0] != 56 or frame[pos+4]:
        return frame
    keys, pos = columns.read_var(frame, pos+6)
    # count, raw and stored dictionary sizes, page stream size, optional
    # decimal rate, then one section varint per dictionary entry.
    for _ in range(4+int(decimal)+keys):
        _, pos = columns.read_var(frame, pos)
    code, end = columns.read_var(frame, pos)
    if not code:
        return frame
    return frame[:pos]+columns.varint(1+2*first)+frame[end:]


def _project(reader, out, version=2, ranked=False, tokens=False, *, plain=None, hashed=None, slim=False, dense=False):
    """Emit related projections together without repeating key parsing or ID permutations."""
    require(plain is None or version in _LAYERED, 'unexpected companion projection')
    require(hashed is None or version in (4, 5), 'unexpected checksum projection')
    require(not slim or (tokens and version >= 4), 'compact projection controls')
    require(not dense or (slim and version >= _PAIRED and plain is None), 'dense projection controls')
    chart = ghx.encode_json(reader.root_chart).encode('utf-8')
    if tokens:
        chart = metadata.encode(chart)
    if slim:
        chart = envelope.encode(chart)
    for target in (out, plain, hashed):
        if target is not None:
            target.write(compact.varint(len(chart)))
            target.write(chart)
            target.write(compact.varint(reader.total))
            target.write(compact.varint(reader.block_count))
    start = 8
    state = columns.PrefixState() if version in _LAYERED else None
    for i in range(reader.block_count):
        end = reader.offsets[i + 1] if i + 1 < reader.block_count else reader.end
        require(36 <= end - start <= ghx.MAX_BLOCK + 41, 'projected frame extent')
        reader.file.seek(start)
        frame = ghx.exact_read(reader.file, end - start)
        carry = state.first if state is not None else 0
        if version >= 3:
            frame = columns.transform(frame, ranked=ranked, state=state,
                                      decimal_columns=version >= 7, paired=version >= _PAIRED, dense=dense)
        if version >= 4:
            _, _, pos = _frame_fields(frame)
            if plain is not None or hashed is not None:
                sibling = _independent(frame, state.first, version >= 7) if carry else frame
                if hashed is not None:
                    hashed.write(compact.varint(len(sibling)))
                    hashed.write(sibling)
                if plain is not None:
                    plain.write(compact.varint(len(sibling)-32))
                    plain.write(sibling[:pos])
                    plain.write(sibling[pos+32:])
            frame = frame[:pos]+frame[pos+32:]
        if slim:
            frame = envelope.shrink(frame, dense=dense)
        if not slim or i+1 < reader.block_count:
            out.write(compact.varint(len(frame)))
        out.write(frame)
        start = end
    require(start == reader.end, 'projected note extent')


def _refine(projected, out, *, slim):
    """Reuse a completed projection. Touch the chart and framing only."""
    projected.seek(0)
    length = compact.read_var(projected.read)
    chart = ghx.exact_read(projected, length)
    chart = envelope.encode(chart) if slim else metadata.encode(chart)
    out.write(compact.varint(len(chart)))
    out.write(chart)
    total = compact.read_var(projected.read)
    blocks = compact.read_var(projected.read)
    out.write(compact.varint(total))
    out.write(compact.varint(blocks))
    for i in range(blocks):
        frame = ghx.exact_read(projected, compact.read_var(projected.read))
        if slim:
            frame = envelope.shrink(frame)
        if not slim or i+1 < blocks:
            out.write(compact.varint(len(frame)))
        out.write(frame)
    require(not projected.read(1), 'projection reuse extent')


def _restore_frames(projected, candidate, max_notes, limit, version, expected, ranked, tokens=False,
                    slim=False):
    """Rebuild just the GHX4 directory. The caller verifies every frame and ID."""
    with projected.open('rb') as src, candidate.open('wb') as out, \
            tempfile.TemporaryFile() as pages, tempfile.TemporaryFile() as entries:
        size = projected.stat().st_size
        length = compact.read_var(src.read)
        require(0 < length <= min(ghx.manifest_budget()*(2 if slim else 1), size - src.tell()), 'chart extent')
        chart = ghx.exact_read(src, length)
        if slim:
            chart = envelope.decode(chart, min(ghx.manifest_budget(), limit))
        if tokens:
            chart = metadata.decode(chart, min(ghx.manifest_budget(), limit))
        chart = ghx.decode_json(chart)
        total = compact.read_var(src.read)
        blocks = compact.read_var(src.read)
        missing = 32 if version >= 4 else 0
        state = columns.PrefixState() if version in _LAYERED else None
        require(0 <= blocks <= total <= max_notes and bool(total) == bool(blocks)
                and blocks <= (size - src.tell()) // (37-missing), 'projected counters or note budget')
        ordered = hashlib.sha256()
        seen = 0

        spool = paged.PageSpool(pages, entries, DIRECTORY_ROWS, False, True)
        out.write(ghx.HEADER.pack(b'GHX1', 4))
        for i in range(blocks):
            length = (size-src.tell() if slim and i+1 == blocks else compact.read_var(src.read))
            maximum = columns.MAX_FILTERED if version >= 3 else columns.MAX_FRAME
            require(36-missing <= length <= min(maximum-missing, size-src.tell()), 'projected frame extent')
            frame = ghx.exact_read(src, length)
            dense = slim and bool(frame[0] & 64)
            if slim:
                frame = envelope.expand(frame, paired=version >= _PAIRED)
            rows, raw, pos = _frame_fields(frame)
            seen += rows
            require(seen <= total, 'projected frame count')
            if missing:
                frame = frame[:pos]+bytes(32)+frame[pos:]
            if version >= 3:
                frame = columns.transform(frame, inverse=True, ranked=ranked, state=state,
                                          decimal_columns=version >= 7, paired=version >= _PAIRED, dense=dense)
            require(pos+32 < len(frame) <= limit-out.tell(), 'strict frame or byte limit')
            if missing:
                view = audit.view_for(frame[0], frame[pos+32:], raw, allow_ghe6=True)
                require(view.rows == rows, 'derived frame count')
                digest = view.verify(ordered=ordered)
                frame = frame[:pos]+digest+frame[pos+32:]
            spool.append(out.tell(), None)
            out.write(frame)
        records = ordered.digest() if missing else expected
        require(records is not None and (expected is None or records == expected), 'derived ordered record mismatch')
        require(not src.read(1) and seen == total, 'projected record count or trailing bytes')
        spool.finish(out, chart, total)
        require(out.tell() <= limit, 'rebuilt directory byte budget')
    with candidate.open('rb') as src:
        return candidate.stat().st_size, old.fingerprint(src), records


@contextmanager
def _restored(source, candidate, max_notes, limit, ghxs, *, zip_member=None,
              max_member_bytes=MAX_ARCHIVE_BYTES):
    import zstandard as zstd
    require(type(ghxs) is bool, 'storage mode')
    require(type(limit) is int and 189 <= limit < 1 << 64, 'archive byte budget')
    require(type(max_notes) is int and 0 <= max_notes < 1 << 64, 'note budget')
    with ExitStack() as stack:
        origin = stack.enter_context(Path(source).open('rb'))
        before = old.signature_fd(origin.fileno())
        require(before == old.signature_path(source), 'storage source identity')
        src = origin
        if zip_member is not None:
            require(type(max_member_bytes) is int and 0 < max_member_bytes < 1 << 64,
                    'ZIP member byte budget')
            require(isinstance(zip_member, str) and zip_member, 'ZIP member name')
            archive = stack.enter_context(zipfile.ZipFile(origin, 'r'))
            matches = [info for info in archive.infolist() if info.filename == zip_member]
            require(len(matches) == 1, 'ZIP member missing or ambiguous')
            entry = matches[0]
            require(not entry.is_dir() and not entry.flag_bits & 1
                    and entry.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
                    'unsupported ZIP member')
            require(0 < entry.file_size <= max_member_bytes, 'ZIP member byte budget')
            src = stack.enter_context(archive.open(entry, 'r'))
        projected = tokens = False
        mode = 0
        if ghxs:
            header = ghx.exact_read(src, 6)
            slim = header[:5] == SLIM_MAGIC
            paired = header[:5] == PAIRED_MAGIC or (slim and bool(header[5] & 32))
            tokens = slim or paired or header[:5] == METADATA_MAGIC
            single = tokens or header[:5] in (SINGLE_HASH_MAGIC, DECIMAL_MAGIC)
            mode = (header[5] >> 5) if tokens else 0
            if slim:
                mode &= 6
            ranked = bool(header[5] & 4)
            allowed = 252 if tokens else 12 if single else 4
            require(header[:5] in MAGICS and mode in metadata.OUTER_MODES
                    and (not paired or header[5] & 16)
                    and (header[5] & ~allowed) < len(compact.STRIDES)
                    and (not ranked or header[4] >= 3), 'GHXS header')
            header += ghx.exact_read(src, (SINGLE_HASH_HEADER_BYTES if single else HEADER_BYTES)-6)
            records = None if single else header[6:38]
            projection = (7 if header[5] & 16 else 6) if tokens else header[4]
            if paired:
                projection = _LAYERED_PAIRED if header[5] & 8 else _PAIRED
            elif projection == 6:
                projection = 5 if header[5] & 8 else 4
            elif projection == 7 and header[5] & 8:
                projection = _LAYERED_DECIMAL
            projected = projection >= 2
        def read_outer(out, budget, minimum):
            if not mode:
                return _read_frame(src, out, budget, minimum)
            data = metadata.read_outer(src, mode, compact.read_var(src.read), budget, minimum)
            out.write(data)
            return len(data), hashlib.sha256(data).digest()

        body = candidate.with_suffix('.frames') if projected else candidate
        with body.open('wb') as out:
            try:
                if ghxs and projection in _LAYERED:
                    with tempfile.TemporaryFile(dir=candidate.parent) as inner:
                        read_outer(inner, min(limit, MAX_INNER_FRAME), 13)
                        inner.seek(0)
                        size, digest = _read_frame(inner, out, limit, minimum=4)
                else:
                    size, digest = read_outer(out, limit - 129 if ghxs and not projected else limit,
                                              4 if projected else 60)
            except zstd.ZstdError as exc:
                raise ValueError('invalid Zstandard frame') from exc
        require(zip_member is None or not src.read(1), 'trailing ZIP member data')
        require(before == old.signature_fd(origin.fileno()) == old.signature_path(source), 'storage changed')
    if ghxs:
        require(hashlib.sha256(header[:-32] + digest).digest() == header[-32:], 'GHXS body binding')
        if projected:
            size, digest, records = _restore_frames(body, candidate, max_notes, limit - 129,
                                                    projection, records, ranked, tokens, slim)
            body.unlink()
        stride = compact.STRIDES[header[5] & 3]
        with paged.PagedReader(candidate) as reader, candidate.open('ab') as out:
            require(reader.revision == 4 and not reader.indexed and reader.total <= max_notes,
                    'GHXS prefix revision or note budget')
            info = compact.write_index(out, old.points(reader, stride), stride=stride,
                                       total=reader.total, blocks=reader.block_count,
                                       source_size=size, source_hash=digest, record_hash=records,
                                       max_bytes=limit - size - embedded.TRAILER.size)
            out.write(embedded.TRAILER.pack(b'GHXO', 6, size, info['index_bytes']))
    with explicit.View(candidate, max_notes) as view:
        require(not ghxs or (view.version == 6 and view.stride == stride and view.archive_hash == digest
                            and view.record_hash == records), 'GHXS restored identity')
        require(view.audit()['total_bytes'] == candidate.stat().st_size <= limit, 'restored physical extent')
        require(before == old.signature_path(source), 'storage changed during verification')
        yield view


def _equal_prefix(left, right, length):
    left.seek(0)
    right.seek(0)
    while length:
        n = min(length, 1 << 20)
        require(ghx.exact_read(left, n) == ghx.exact_read(right, n), 'stored byte inverse')
        length -= n


def pack(source, destination, max_notes=ghx.DEFAULT_LIMIT, *, ghxs=True, level=19,
         optimize=False, try_columns=False, derive_digests=False, single_hash=False, decimal_columns=False,
         maximum=False, fast=False, engine_v10=False, _inspect=None):
    """Compare actual bytes, then independently admit the complete winner before publication."""
    dest = _destination(source, destination)
    require(type(ghxs) is bool and type(optimize) is bool and type(engine_v10) is bool, 'storage mode')
    require(ghxs or not (optimize or engine_v10), 'optimization and engine v10 require GHXS')
    require(type(try_columns) is bool and (not try_columns or optimize), 'column storage mode')
    require(type(derive_digests) is bool and (not derive_digests or optimize), 'compact storage mode')
    require(type(single_hash) is bool and (not single_hash or optimize), 'single hash storage mode')
    require(type(decimal_columns) is bool and (not decimal_columns or optimize), 'decimal column mode')
    require(type(maximum) is bool and (not maximum or optimize), 'maximum storage mode')
    require(type(fast) is bool and (not fast or (optimize and not maximum)), 'fast storage mode')
    require(not engine_v10 or
            (optimize and not (maximum or fast or derive_digests or single_hash or decimal_columns)),
            'engine v10 selects its own GHXS projection set')
    decimal_columns = decimal_columns or maximum or fast
    single_hash = single_hash or decimal_columns
    derive_digests = derive_digests or single_hash
    require(type(max_notes) is int and 0 <= max_notes < 1 << 64, 'note budget')
    require(type(level) is int and 1 <= level <= 22, 'Zstandard compression level')
    with explicit.View(source, max_notes) as view, tempfile.TemporaryDirectory(
            prefix='.ghxs-', dir=dest.parent) as tmp:
        require(not ghxs or view.version == 6, 'GHXS requires GHXO v6')
        original = view.audit()
        stored = Path(tmp) / 'stored'
        trial = Path(tmp) / 'trial'
        restored = Path(tmp) / 'restored.ghxo'
        length = view.archive_size if ghxs else original['total_bytes']
        projection_limit = length
        results = []
        winner = None
        stopped = repeated_inner = reused_projections = 0

        def offer(src, size, fmt, digest, candidate_level, ranked=False, inner_level=None,
                  tokens=False, mode=0, encoded=None, slim=False, dense=False, align_bytes=0):
            nonlocal winner, stopped
            # Reorder evaluation without changing the tie-break: earlier
            # wire, unranked, first level. Preserve the baseline measurement.
            preference = (2 if slim else int(tokens), fmt, ranked, dense)
            with trial.open('wb') as out:
                if fmt:
                    flags = compact.STRIDES.index(view.stride) | (4 if ranked else 0)
                    if tokens:
                        flags |= (8 if fmt in _LAYERED else 0) | (16 if fmt >= 7 else 0)
                        if slim:
                            flags |= 32 if fmt >= _PAIRED else 0
                            magic = SLIM_MAGIC
                        else:
                            magic = PAIRED_MAGIC if fmt >= _PAIRED else METADATA_MAGIC
                        header = magic + bytes((flags | (mode << 5),))
                        fmt = magic[4]
                    elif fmt in (7, _LAYERED_DECIMAL):
                        header = DECIMAL_MAGIC + bytes((flags | (8 if fmt == _LAYERED_DECIMAL else 0),))
                        fmt = 7
                    elif single_hash and fmt >= 4:
                        # The shorter header dominates the identical v4/v5 body.
                        header = SINGLE_HASH_MAGIC + bytes((flags | (8 if fmt == 5 else 0),))
                        fmt = 6
                    else:
                        header = MAGICS[fmt-1] + bytes((flags,)) + view.record_hash
                    out.write(header + hashlib.sha256(header + digest).digest())
                if encoded is None:
                    if (maximum or fast or engine_v10) and winner and size > 128 << 10:
                        limit = winner[0] - (preference >= winner[1])
                        if not _bounded_frame(src, out, size, candidate_level, limit):
                            stopped += 1
                            return
                    else:
                        _write_frame(src, out, size, candidate_level)
                else:
                    out.write(encoded)
            info = dict(ghxs_version=fmt, ranked=ranked, level=candidate_level, stored_bytes=trial.stat().st_size)
            if tokens:
                info['outer_mode'] = mode
                if slim:
                    info['paired'] = bool(flags & 32)
                    info['decimal_columns'] = bool(flags & 16)
                    info['compact_properties'] = dense
            if inner_level is not None:
                info.update(inner_level=inner_level, inner_bytes=size)
                if align_bytes:
                    info['inner_alignment'] = align_bytes
            results.append((preference, info))
            rank = (info['stored_bytes'], preference)
            if winner is None or rank < winner:
                trial.replace(stored)
                winner = rank

        # Reuse the winning v6/v7 projection. For inputs up to 64 MiB we
        # can also prepare v7 from its layered sibling and v3/v4 from v5,
        # sharing dictionary and ID work. Larger inputs use less scratch disk.
        retained = Path(tmp)/'retained'
        scratch = Path(tmp)/'frames'

        tested = set()
        quick_layer_fits = False

        def evaluate(fmt, ranked, tokens=False, prior_digest=None, *, reuse=None, slim=False, dense=False,
                     quick=False):
            nonlocal repeated_inner, reused_projections, quick_layer_fits, projection_limit
            if slim:
                tested.add((fmt, ranked, dense))
            target = Path(tmp)/'slim' if slim else scratch
            previous = winner

            def prepared(version):
                return Path(tmp)/('prepared-%d-%d' % (version, ranked))

            cached = maximum and not tokens and prepared(fmt).is_file()
            if cached:
                prepared(fmt).replace(target)
            with target.open('r+b' if cached else 'w+b') as body:
                if cached:
                    reused_projections += 1
                    body.seek(0, 2)
                elif reuse is not None:
                    with reuse.open('rb') as base:
                        _refine(base, body, slim=slim)
                else:
                    with ExitStack() as stack:
                        plain = hashed = None
                        if maximum and not tokens and length <= 64 << 20:
                            if fmt in (5, _LAYERED_DECIMAL):
                                plain = stack.enter_context(prepared(fmt-1).open('wb'))
                            if fmt in (4, 5):
                                hashed = stack.enter_context(prepared(3).open('wb'))
                        _project(view.reader, body, fmt, ranked, tokens, plain=plain, hashed=hashed,
                                 slim=slim, dense=dense)
                extent = body.tell()
                if fmt >= 3 and extent > length and not engine_v10:
                    return None
                if engine_v10:
                    # The engine needs v10 even when a projection is larger
                    # than the original. Budget the actual bytes for replay.
                    projection_limit = max(projection_limit, extent)
                digest = old.fingerprint(body)
                if digest == prior_digest:
                    return digest

                def outer(src, size, levels, inner_level=None, align_bytes=0):
                    if quick:
                        levels = (3, 19) if size <= 128 << 10 else (3, 14)
                    for candidate_level in dict.fromkeys(levels):
                        offer(src, size, fmt, digest, candidate_level, ranked, inner_level, tokens,
                              slim=slim, dense=dense, align_bytes=align_bytes)
                    if tokens and size <= metadata.MAX_OUTER:
                        src.seek(0)
                        for mode, encoded in metadata.alternatives(ghx.exact_read(src, size),
                                                                   extreme=fmt >= _PAIRED and not quick,
                                                                   fast=quick, allow_brotli=not engine_v10):
                            offer(src, size, fmt, digest, None, ranked, inner_level, True, mode, encoded,
                                  slim=slim, dense=dense, align_bytes=align_bytes)

                if fmt in _LAYERED:
                    seen = set()
                    settings = [(i, 0) for i in ((3,) if quick else (3, 14, 19, 22))]
                    if slim and extent >= 65536:
                        settings += [(19, 65536), (19, 131072)]
                        if not quick:
                            settings.append((22, 131072))
                    elif quick:
                        settings.append((19, 0))
                    for inner_level, align_bytes in settings:
                        with tempfile.TemporaryFile(dir=tmp) as inner:
                            complete = (_aligned_inner(body, inner, extent, inner_level, align_bytes)
                                        if align_bytes else _inner_frame(body, inner, extent, inner_level))
                            if complete:
                                if (dense and not ranked and (inner_level == 3 or
                                        (inner_level == 19 and (align_bytes or extent < 65536)))):
                                    quick_layer_fits = True
                                if maximum or quick:
                                    inner.seek(0)
                                    data = inner.read()
                                    if data in seen:
                                        repeated_inner += 1
                                        continue
                                    seen.add(data)
                                outer(inner, inner.tell(), (3, 14, 19, 22), inner_level, align_bytes)
                else:
                    levels = [level, 3, 14, 16, 19, 22]
                    if fmt in (4, 7, _PAIRED):
                        levels.append(17)
                        if extent <= 1 << 20:
                            levels.extend((1, 9, 20))
                    outer(body, extent, levels)
            if maximum and not tokens and fmt >= 4 and winner != previous:
                target.replace(retained)
            return digest

        if engine_v10:
            # Compare only streams accepted by the desktop reader. Always
            # try independent frames, even if a layered trial hits the 1 MiB cap.
            formats = [4, 7, _PAIRED]
            if view.blocks > 1:
                formats.extend((5, _LAYERED_DECIMAL, _LAYERED_PAIRED))
            for fmt in formats:
                opts = dict(tokens=True, slim=True, dense=fmt >= _PAIRED)
                unranked = evaluate(fmt, False, **opts)
                evaluate(fmt, True, prior_digest=unranked, **opts)
                if fmt >= _PAIRED:
                    unranked = evaluate(fmt, False, tokens=True, slim=True)
                    evaluate(fmt, True, tokens=True, slim=True, prior_digest=unranked)
        else:
            offer(view.reader.file, length, int(ghxs), view.archive_hash, min(level, 3) if fast else level)
        if optimize and not fast and not engine_v10:
            formats = list(range(2, 6 if derive_digests else 4 if try_columns else 3))
            if decimal_columns:
                formats.extend((7, _LAYERED_DECIMAL))
            if maximum:
                formats.reverse()
            try_ranks = True
            for fmt in formats:
                if fmt in _LAYERED and view.blocks < 8:
                    continue
                unranked = evaluate(fmt, False)
                if fmt >= 3 and try_ranks:
                    ordered = evaluate(fmt, True, prior_digest=unranked)
                    # Ranking depends only on the source dictionary and page
                    # modes. An identical projection proves identity for
                    # every later filter using those same input frames.
                    if unranked is not None and ordered == unranked:
                        try_ranks = False
            if maximum:
                # Refine only the winning projection. Ties keep the older wire.
                with stored.open('rb') as current:
                    wire = ghx.exact_read(current, 6)
                if wire[4] in (6, 7):
                    fmt = (7 if wire[4] == 7 else 4) + bool(wire[5] & 8)
                    ranked = bool(wire[5] & 4)
                    digest = evaluate(fmt, ranked, tokens=True, reuse=retained)
                    if digest is not None:
                        evaluate(fmt, ranked, tokens=True, reuse=scratch, slim=True)
                    if wire[4] == 7:
                        # Keep the predictor and ID order fixed. Only the
                        # representation of the literal dictionary changes.
                        paired = _PAIRED + bool(wire[5] & 8)
                        changed = evaluate(paired, ranked, tokens=True, prior_digest=digest)
                        if changed is not None and changed != digest:
                            evaluate(paired, ranked, tokens=True, reuse=scratch, slim=True)
                            evaluate(paired, ranked, tokens=True, slim=True, dense=True)
        if fast or maximum:
            # The best v6/v7 ordering need not be the best v10 ordering.
            # Include the fast path even when a different projection won
            # earlier. Leave the legacy search and its tie breaks intact.
            if maximum and level > 3:
                offer(view.reader.file, length, 1, view.archive_hash, 3)

            def quick_trial(fmt, ranked, dense):
                if (fmt, ranked, dense) not in tested:
                    evaluate(fmt, ranked, tokens=True, slim=True, dense=dense, quick=True)

            layered = view.blocks >= 8
            quick_trial(_PAIRED+layered, False, True)
            if layered and not quick_layer_fits:
                layered = False
                quick_trial(_PAIRED, False, True)

            def quick_cost():
                if fast:
                    return winner[0]
                # Any completed mandatory fast trial is an upper bound.
                # If pruning hid its final size, try the optional paths too.
                return min((info['stored_bytes'] for pref, info in results if
                            (info['ghxs_version'] == 1 and info['level'] == min(3, level)) or
                            (pref == (2, _PAIRED+layered, False, True) and info['level'] == 3
                             and info.get('inner_level', 3) == 3)), default=float('inf'))

            cost = quick_cost()
            if cost > 8192:
                quick_trial(_PAIRED+layered, True, True)
            if (winner[0] if fast else cost) > 128 << 10:
                quick_trial(4, True, False)
        trials = [item for _, item in sorted(results, key=lambda pair: pair[0])]
        best = min(trials, key=lambda row: row['stored_bytes'])
        require(winner[0] == best['stored_bytes'] == stored.stat().st_size, 'storage trial accounting')
        if engine_v10:
            require(best['ghxs_version'] == 10 and best['outer_mode'] in (0, 2, 4), 'engine v10 output')
        projected = best['ghxs_version'] >= 2
        # Both the projected bytes and the regenerated file are bounded.
        # A rebuilt index or chart envelope may grow relative to the source.
        limit = projection_limit
        if ghxs:
            limit += 256 + 25 * view.entries
            if projected:
                limit += ghx.manifest_budget() + view.blocks * 96
        with _restored(stored, restored, max_notes, limit, ghxs) as replay:
            report = replay.audit(original['record_sha256'])
            for key in ('explicit_ids', 'logical_id_bits', 'packed_id_bytes', 'blocks',
                        'payload_bytes', 'tag_counts', 'stride_counts', 'width_counts'):
                require(original[key] == report[key], 'restored note evidence changed')
            require(view.stride == replay.stride and view.reader.end == replay.reader.end
                    and ghx.encode_json(view.reader.root_chart) == ghx.encode_json(replay.reader.root_chart),
                    'restored chart identity')
            _equal_prefix(view.reader.file, replay.reader.file, view.reader.end if projected else length)
            if _inspect is not None:
                _inspect(replay)
        view._stable()
        require(view.source_signature == old.signature_path(source), 'archive changed during storage')
        os.link(stored, dest)
    result = dict(report, **best, original_bytes=original['total_bytes'], rebuilt_index=ghxs,
                  trials=trials, stopped_trials=stopped, repeated_inner_frames=repeated_inner,
                  reused_projections=reused_projections, fast=fast)
    metric = 'saved_vs_first_v10_trial' if engine_v10 else 'saved_vs_baseline'
    result[metric] = trials[0]['stored_bytes'] - best['stored_bytes']
    return result


def exact_frames(count, raw):
    """Offer at most six sub-page divisors, with no trailing short frame.

    Sample both large frames (less metadata) and small ones (more compact
    byte streams). The dictionary and byte caps can still split a frame.
    """
    if count < 8 * 8192 or raw <= 0:
        return []
    upper = min(65535, count // 8, (7 << 20) * count // raw)
    sizes = [r for r in range(upper, 8191, -1) if count % r == 0]
    large = [r for r in sizes if r > 16384][:3]
    small = [r for r in sizes if r <= 16384][:3]
    return large + small


def _json_candidate(source, path, max_notes, align_rows, packing, initial):
    """Stream original JSON directly to a private GHXO v6 candidate.

    The caller must pass the result through explicit.View and compare the
    final transport with the source before installation. Only one frame's
    records, keys and positive-width IDs are buffered here.
    """
    return _candidate(source, path, max_notes, align_rows, packing, initial, json_input=True)


def _candidate(source, path, max_notes, align_rows, packing, initial, *, json_input=False):
    """Write one private GHXO. The caller admits it independently in pack()."""
    require(type(max_notes) is int and 0 <= max_notes < 1 << 64, 'note budget')
    require(packing in header.PACKING, 'GHE6 storage packing')
    target = (7 << 20) if align_rows else explicit.RAW_TARGET
    total = logical_bits = window_bytes = 0
    ordered = hashlib.sha256()
    raw = bytearray()
    ids = array('H')
    keys = {}
    with ExitStack() as stack:
        page_rows = 16
        if json_input:
            src = stack.enter_context(open(source, encoding='utf-8', newline=''))
        else:
            # Portable authoring uses revision 1. Small indexed desktop
            # charts use revision 2. Neither needs a paged or JSON copy.
            with open(source, 'rb') as probe:
                require(initial == old.signature_fd(probe.fileno()), 'source identity changed')
                magic, revision = ghx.HEADER.unpack(ghx.exact_read(probe, ghx.HEADER.size))
            require(magic == b'GHX1', 'expected an ordinary GHX source')
            flat = revision in (1, 2)
            if flat:
                reader = stack.enter_context(ghx.Reader(source))
                blocks = len(reader.offsets)
            else:
                reader = stack.enter_context(paged.PagedReader(source))
                require(reader.base_revision in (3, 4), 'explicit source requires an untrained GHX')
                page_rows = reader.page_rows
                blocks = reader.block_count
            src = reader.file
        require(initial == old.signature_fd(src.fileno()), 'source identity changed')
        out = stack.enter_context(path.open('xb'))
        pages = stack.enter_context(tempfile.TemporaryFile(dir=path.parent))
        entries = stack.enter_context(tempfile.TemporaryFile(dir=path.parent))
        spool = paged.PageSpool(pages, entries, page_rows, False, True)
        out.write(ghx.HEADER.pack(b'GHX1', 4))

        def flush():
            nonlocal logical_bits
            if not ids:
                return
            # Reuse the same GHE6 inverse and per-ID checks as paged input.
            [(wire, info)] = header.from_ids(raw, keys, ids, (65536,), packing=packing)
            require(info['explicit_ids'] == len(ids), 'source slot count')
            logical_bits += info['logical_id_bits']
            ordered.update(raw)
            spool.append(out.tell(), None)
            paged.write_block(out, audit.GHE6_TAG, len(ids), len(raw), ghx.digest(raw), wire, True)
            raw.clear()
            del ids[:]
            keys.clear()

        def append(section, data):
            nonlocal total, window_bytes
            require(total < max_notes, 'note budget exceeded')
            require(0 < len(data) <= ghx.MAX_NOTE and section < 1 << 32, 'note or section exceeds limit')
            size = ghx.RECORD.size + len(data)
            # A vocabulary cut does not shift the next byte or ordinal
            # boundary, including the former 4 MiB JSON input windows.
            if window_bytes + size > target or (align_rows and total % align_rows == 0):
                flush()
                window_bytes = 0
            key = section.to_bytes(4, 'little') + data
            if len(keys) == explicit.KEY_LIMIT and key not in keys:
                flush()
            ids.append(keys.setdefault(key, len(keys)))
            raw.extend(ghx.RECORD.pack(section, len(data)))
            raw.extend(data)
            total += 1
            window_bytes += size

        if json_input:
            def emit(section, note, original):
                append(section, original.encode('utf-8'))

            chart = ghx.parse_chart(src, emit, raw_notes=True)
        else:
            # First validate the complete source using the independent
            # decoder. Read each block anew for actual encoding.
            if flat:
                checked = validate_ghx.validate(source, max_notes, reuse_decoded_blocks=False)
            else:
                checked = validate_paged.validate(source, max_notes, reuse_decoded_blocks=False,
                                                  cache_note_checks=True)
            require(initial == old.signature_fd(src.fileno()) == old.signature_path(source),
                    'source identity changed')
            for i in range(blocks):
                tag, rows, size, digest, payload = reader.block_payload(i)
                block = reader.decode_payload(tag, payload, size)
                require(len(block) == size and ghx.digest(block) == digest, 'source block digest')
                pos = 0
                for _ in range(rows):
                    require(pos+8 <= size, 'short source record')
                    section, n = ghx.RECORD.unpack_from(block, pos)
                    pos += 8
                    require(n <= size-pos, 'source record extent')
                    append(section, block[pos:pos+n])
                    pos += n
                require(pos == size, 'source block extent')
                if not align_rows:
                    flush()
                    window_bytes = 0
            chart = reader.chart if flat else reader.root_chart
        flush()
        if not json_input:
            require(checked['actual_notes'] == total == reader.total
                    and checked['record_sha256'] == ordered.hexdigest(), 'source occurrence identity')
        spool.finish(out, chart, total)
        require(initial == old.signature_fd(src.fileno()) == old.signature_path(source), 'source identity changed')
    length = path.stat().st_size
    with paged.PagedReader(path) as reader, path.open('ab') as out:
        require(reader.total == total and ghx.encode_json(reader.root_chart) == ghx.encode_json(chart),
                'candidate metadata')
        report = compact.write_index(out, old.points(reader, 4096), stride=4096,
                                     total=total, blocks=reader.block_count, source_size=length,
                                     source_hash=old.fingerprint(reader.file), record_hash=ordered.digest())
        out.write(embedded.TRAILER.pack(b'GHXO', 6, length, report['index_bytes']))
    return dict(notes=total, record_sha256=ordered.hexdigest(), source_bytes=initial[2],
                logical_id_bits=logical_bits)


def build(source, destination, max_notes=ghx.DEFAULT_LIMIT, *, ghxs=True, level=19,
          align_rows=0, packing=None, expected=None, derive_digests=False, single_hash=False,
          decimal_columns=False, maximum=False, fast=False, engine_v10=False, wr_list=False, source_chart=None):
    """Build verified v6 storage from Psych JSON or an ordinary untrained GHX.

    An optional digest is over ordered (<II>, note bytes) records. Check it
    before installing the result, including when input and output share a disk.
    """
    dest = _destination(source, destination)
    require(type(align_rows) is int and 0 <= align_rows <= 1 << 20, 'ordinal alignment')
    require(type(ghxs) is bool and type(level) is int and 1 <= level <= 22, 'storage settings')
    if expected is not None:
        require(isinstance(expected, str) and len(expected) == 64
                and all(c in '0123456789abcdef' for c in expected.lower()), 'trusted digest')
    require(type(fast) is bool and (not fast or (ghxs and not maximum)), 'fast storage mode')
    require(type(engine_v10) is bool and (not engine_v10 or
            (ghxs and not (maximum or fast or derive_digests or single_hash or decimal_columns)
             and packing in (None, 'columns-literal'))), 'engine v10 requires GHXS with literal columns')
    auto_frames = maximum and not align_rows and packing is None
    if packing is None:
        packing = 'columns-literal' if decimal_columns or maximum or fast or engine_v10 else 'standard'
    initial = old.signature_path(source)
    with tempfile.TemporaryDirectory(prefix='.ghxs-build-', dir=dest.parent) as tmp:
        path, stored = Path(tmp) / 'archive.ghxo', Path(tmp) / 'stored'
        chart = Path(source).suffix.lower() == '.json'
        require(source_chart is None or (wr_list and not chart),
                'provide --source-chart only for WR builds from GHX')
        review = None
        if wr_list:
            from wr_list import Review, check_path
            check_path(source)
            check_path(dest)
            require(chart or source_chart is not None, 'WR build from GHX requires --source-chart')
            review = Review(source if chart else source_chart)

        census = metadata_root = None

        def compare_source(verified):
            nonlocal census, metadata_root
            from audit_explicit_ordinal import check_occurrences
            census = check_occurrences(verified, source if chart else source_chart,
                                       max_notes, raw_notes=True, review=review)
            metadata_root = verified.reader.root_chart

        def encode(rows, mode, target):
            if chart:
                original = _json_candidate(source, path, max_notes, rows, mode, initial)
            else:
                original = _candidate(source, path, max_notes, rows, mode, initial)
            require(expected is None or original['record_sha256'] == expected.lower(),
                    'trusted ordered record digest mismatch')
            # Reuse the restored reader for the independent source walk
            # when this layout is final. In a multi-layout search we must
            # compare only the winner, once all candidate sizes are known.
            fixed = not auto_frames or original['logical_id_bits'] > 2*original['notes']
            inspect = compare_source if (chart or review is not None) and fixed and target == stored else None
            data = pack(path, target, max_notes, ghxs=ghxs, level=level, optimize=ghxs,
                        try_columns=ghxs and mode.startswith('columns'), derive_digests=derive_digests,
                        single_hash=single_hash, decimal_columns=decimal_columns, maximum=maximum,
                        fast=fast, engine_v10=engine_v10, _inspect=inspect)
            path.unlink()
            require(data['record_sha256'] == original['record_sha256']
                    and data['explicit_ids'] == original['notes']
                    and data['logical_id_bits'] == original['logical_id_bits']
                    and initial == old.signature_path(source), 'source identity changed')
            data.update(notes=original['notes'], source_bytes=original['source_bytes'],
                        align_rows=rows, packing=mode, trusted_digest_matched=expected is not None)
            return data

        report = encode(align_rows, packing, stored)
        if auto_frames and report['logical_id_bits'] <= 2 * report['notes']:
            # Keep only one winning archive and the costs of the other cuts.
            def summary(data):
                return {k: data[k] for k in ('align_rows', 'packing', 'blocks', 'logical_id_bits', 'stored_bytes')}

            layouts = [summary(report)]
            candidate = Path(tmp)/'trial'
            for rows in exact_frames(report['notes'], report['raw_record_bytes']):
                trial = encode(rows, 'front', candidate)
                require(trial['notes'] == report['notes'] and trial['record_sha256'] == report['record_sha256'],
                        'aligned records changed')
                layouts.append(summary(trial))
                if trial['stored_bytes'] < report['stored_bytes']:
                    candidate.replace(stored)
                    report = trial
                else:
                    candidate.unlink()
            report['layout_trials'] = layouts
            report['saved_vs_first_layout'] = layouts[0]['stored_bytes'] - report['stored_bytes']
        if chart or review is not None:
            # Read the original through the streaming parser and independently
            # consume all ID slots from the final transport before publication.
            if census is None:
                with open_view(stored, max_notes, ghxs=ghxs) as verified:
                    compare_source(verified)
            if review is not None:
                report['wr_list'] = review.finish(metadata_root, census, stored, output_dir=dest.parent)
            require(census['source_occurrences_compared'] == report['explicit_ids']
                    and census['record_sha256'] == report['record_sha256']
                    and initial == old.signature_path(source), 'JSON source changed during audit')
            report['occurrence_conformance'] = census
            if chart:
                report.update(source_format='json', source_bytes=Path(source).stat().st_size,
                              direct_json=True, intermediate_bytes=0)
        os.link(stored, dest)
    return report


def unpack(source, destination, max_notes=ghx.DEFAULT_LIMIT, *, ghxs=True,
           max_archive_bytes=MAX_ARCHIVE_BYTES):
    dest = _destination(source, destination)
    with tempfile.TemporaryDirectory(prefix='.ghxs-', dir=dest.parent) as tmp:
        candidate = Path(tmp) / 'restored.ghxo'
        with _restored(source, candidate, max_notes, max_archive_bytes, ghxs) as view:
            report = view.audit()
        os.link(candidate, dest)
    return report


@contextmanager
def open_view(source, max_notes=ghx.DEFAULT_LIMIT, *, ghxs=True, max_archive_bytes=MAX_ARCHIVE_BYTES):
    """Materialize and admit once. Keep the temporary archive alive while querying."""
    with tempfile.TemporaryDirectory(prefix='.ghxs-') as tmp:
        path = Path(tmp) / 'archive.ghxo'
        with _restored(source, path, max_notes, max_archive_bytes, ghxs) as view:
            yield view


@contextmanager
def open_zip_view(source, member, max_notes=ghx.DEFAULT_LIMIT, *,
                  max_archive_bytes=MAX_ARCHIVE_BYTES, max_member_bytes=MAX_ARCHIVE_BYTES):
    """Read one explicitly selected transport from a ZIP, without extracting the member.

    The restored GHXO and its indexes still use private temporary storage.
    Both transport and restored-byte budgets apply; normal admission is unchanged.
    """
    require(isinstance(member, str), 'ZIP member name')
    name = member.lower()
    require(name.endswith(('.ghxs', '.ghxo.zst')), 'ZIP member must be GHXS or GHXO.ZST')
    try:
        with tempfile.TemporaryDirectory(prefix='.ghxs-zip-') as tmp:
            path = Path(tmp) / 'archive.ghxo'
            with _restored(source, path, max_notes, max_archive_bytes, name.endswith('.ghxs'),
                           zip_member=member, max_member_bytes=max_member_bytes) as view:
                yield view
    except zipfile.BadZipFile as exc:
        raise ValueError('invalid ZIP archive or member CRC') from exc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('build', 'pack', 'optimize', 'unpack'))
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    parser.add_argument('--format', choices=('ghxs', 'zstd'), default='ghxs')
    parser.add_argument('--max-notes', type=int, default=ghx.DEFAULT_LIMIT)
    parser.add_argument('--level', type=int, default=19)
    parser.add_argument('--max-archive-bytes', type=int, default=MAX_ARCHIVE_BYTES)
    parser.add_argument('--align-rows', type=int, default=0, help='build only, cut at ordinal multiples')
    parser.add_argument('--packing', choices=header.PACKING, help='build only, default columns-literal with --decimal-columns and standard otherwise')
    parser.add_argument('--expected-sha256', help='build only, trusted ordered record SHA-256')
    parser.add_argument('--columns', action='store_true', help='also try the v3 filter during optimize')
    parser.add_argument('--compact', action='store_true', help='also try v4 and v5 with frame hashes rebuilt at open')
    parser.add_argument('--single-hash', action='store_true',
                        help='include GHXS v6, deriving the ordered SHA-256 from the verified projection')
    parser.add_argument('--decimal-columns', action='store_true',
                        help='also try GHXS v7 for exact timestamps, lanes and suffixes (implies --single-hash)')
    search = parser.add_mutually_exclusive_group()
    search.add_argument('--fast', action='store_true',
                        help='compare a low-level v1 baseline with a reduced set of v10 trials')
    search.add_argument('--maximum', action='store_true',
                        help='try GHXS v8-v10 and, for automatic build layouts, exact frame sizes for small alphabets')
    search.add_argument('--engine-v10', action='store_true',
                        help='build a GHXS v10 transport for the full desktop reader, without optional Brotli')
    parser.add_argument('--wr-list', action='store_true',
                        help='build only, verify WR list v1.0 individual data before publication')
    parser.add_argument('--source-chart', type=Path, help='original Psych JSON for a WR build from GHX')
    args = parser.parse_args()
    if args.engine_v10 and (args.action != 'build' or args.format != 'ghxs' or args.columns or args.compact
                            or args.single_hash or args.decimal_columns or args.packing not in (None, 'columns-literal')):
        parser.error('--engine-v10 selects literal columns and its own projection set for GHXS build')
    if (args.wr_list or args.source_chart) and args.action != 'build':
        parser.error('--wr-list and --source-chart apply to build')
    if (args.compact or args.single_hash or args.decimal_columns or args.maximum) and (args.action not in ('build', 'optimize') or args.format != 'ghxs'):
        parser.error('--compact, --single-hash, --decimal-columns and --maximum apply to GHXS build and optimize')
    if args.fast and (args.format != 'ghxs' or args.action not in ('build', 'optimize') or args.columns
                      or args.compact or args.single_hash or args.decimal_columns):
        parser.error('--fast applies to GHXS build/optimize and selects its own projection set')
    if args.columns and args.action != 'optimize':
        parser.error('--columns applies to optimize, build uses --packing columns or columns-literal')
    if args.action != 'build' and (args.align_rows or args.packing is not None or args.expected_sha256 is not None):
        parser.error('alignment, packing and source digest require build')
    if args.action != 'unpack' and args.max_archive_bytes != MAX_ARCHIVE_BYTES:
        parser.error('the archive byte limit applies to unpack')
    if args.action == 'unpack' and args.level != 19:
        parser.error('the compression level applies to encoding')
    settings = dict(ghxs=args.format == 'ghxs', max_notes=args.max_notes)
    if args.action == 'build':
        result = build(args.source, args.destination, level=args.level, align_rows=args.align_rows,
                       packing=args.packing, expected=args.expected_sha256, derive_digests=args.compact,
                       single_hash=args.single_hash, decimal_columns=args.decimal_columns,
                       maximum=args.maximum, fast=args.fast, engine_v10=args.engine_v10,
                       wr_list=args.wr_list, source_chart=args.source_chart, **settings)
    elif args.action == 'unpack':
        result = unpack(args.source, args.destination, max_archive_bytes=args.max_archive_bytes, **settings)
    else:
        result = pack(args.source, args.destination, level=args.level, optimize=args.action == 'optimize',
                      try_columns=args.columns, derive_digests=args.compact,
                       single_hash=args.single_hash, decimal_columns=args.decimal_columns,
                       maximum=args.maximum, fast=args.fast, **settings)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
