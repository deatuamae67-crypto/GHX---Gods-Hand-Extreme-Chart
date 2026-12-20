"""GHCM v1. Experimental sequential archive with one physical token per occurrence."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

import ghx
from continuous_mixer_research import Coder
from ordinal_file_identity import signature_fd, signature_path
import strict_metadata_research as metadata
import wr_list

MAGIC = b'GHCM\x01'
MAX_RAW = 1 << 30   # default decoded-record budget, configurable
GROUP = 256         # bounds lookahead only, never resets the model
SCALE = 10**16
_COMPACT = re.compile(rb'\[([0-9]{1,18})(?:\.([0-9]{1,16}))?,([0-7]),')
META, SECTION, MASK, PRECISION, CLOCK, TAG, LENGTH, TAIL, LITERAL, HOLD = range(10)


def require(ok, message):
    if not ok:
        raise ValueError('GHCM: ' + message)


def _varint(n):
    require(0 <= n < 1 << 128, 'unsigned integer out of range')
    while n >= 128:
        yield (n & 127) | 128
        n >>= 7
    yield n


def _integer(get):
    n = 0
    for shift in range(0, 128, 7):
        byte = get()
        n |= (byte & 127) << shift
        if byte < 128:
            require((not shift or byte) and n < 1 << 128, 'noncanonical integer')
            return n
    raise ValueError('GHCM: unterminated integer')


def _put(coder, field, n):
    for byte in _varint(n):
        coder.byte(field, byte)


def _get(coder, field):
    return _integer(lambda: coder.byte(field))


def _blob(coder, field, data):
    _put(coder, LENGTH, len(data))
    for byte in data:
        coder.byte(field, byte)


def _read_blob(coder, field, remaining):
    n = _get(coder, LENGTH)
    require(0 < n <= min(remaining, ghx.MAX_NOTE), 'token length')
    return bytes(coder.byte(field) for _ in range(n))


def _time(ticks, scale):
    require(0 <= scale <= 16 and 0 <= ticks < 10**34, 'time bounds')
    whole, part = divmod(ticks, SCALE)
    suffix = '.' + str(part).zfill(16)[:scale] if scale else ''
    return (str(whole) + suffix).encode('ascii')


class _Writer:
    def __init__(self, coder, chords):
        self.coder, self.chords = coder, chords
        self.key = None
        self.section = self.previous = self.delta = 0
        self.group = []
        self.buffered = self.mask = self.timestamps = 0

    def add(self, section, note, token):
        match = _COMPACT.match(token) if 0 <= note[1] < 8 else None
        if not match:
            self.flush()
            _put(self.coder, SECTION, section - self.section)
            self.section = section
            if self.chords:
                self.coder.byte(MASK, 0)
            else:
                self.coder.byte(TAG, 0, mask=0)
            _blob(self.coder, LITERAL, token)
            self.coder.occurrence(note[1])
            self.timestamps += 1
            return
        fraction = match[2] or b''
        ticks = int(match[1]) * SCALE + int(fraction.ljust(16, b'0'))
        key = section, ticks, len(fraction)
        if (not self.chords or key != self.key or len(self.group) >= GROUP
                or self.buffered + len(token) > ghx.MAX_NOTE):
            self.flush()
        self.key = key
        lane = note[1]
        self.mask |= 1 << lane
        self.group.append((lane, token[match.end():]))
        self.buffered += len(token)

    def flush(self):
        if not self.group:
            return
        coder = self.coder
        section, ticks, scale = self.key
        _put(coder, SECTION, section - self.section)
        self.section = section
        if self.chords:
            coder.byte(MASK, self.mask)

        def put_time():
            coder.byte(PRECISION, scale)
            unit = 10**(16 - scale)
            diff = ticks // unit - (self.previous + self.delta) // unit
            _put(coder, CLOCK, 2 * diff if diff >= 0 else -2 * diff - 1)
            self.delta, self.previous = ticks - self.previous, ticks

        if self.chords:
            put_time()
        for i, (lane, tail) in enumerate(self.group):
            rank = (self.mask & ((1 << lane) - 1)).bit_count() if self.chords else lane
            tag = rank | (8 if i + 1 == len(self.group) else 0)
            if tail != b'0]':
                tag |= 32 if len(tail) <= 19 and tail[:-1].isdigit() else 16
            coder.byte(TAG, tag, mask=self.mask if self.chords else 0)
            if not self.chords:
                put_time()
            if tag & 16:
                _blob(coder, TAIL, tail)
            elif tag & 32:
                _put(coder, HOLD, int(tail[:-1]))
            coder.occurrence(lane)
        self.timestamps += 1
        self.group.clear()
        self.buffered = self.mask = 0


class _Audit:
    def __init__(self, max_notes, max_bytes):
        require(0 <= max_notes < 1 << 64 and 0 <= max_bytes < 1 << 128, 'resource limits')
        self.max_notes, self.max_bytes = max_notes, max_bytes
        self.count = self.size = 0
        self.sha = hashlib.sha256()

    def add(self, section, note, token):
        wr_list.individual_note(note)
        self.count += 1
        self.size += ghx.RECORD.size + len(token)
        require(self.count <= self.max_notes and self.size <= self.max_bytes, 'record budget')
        require(section < 1 << 32 and 0 < len(token) <= ghx.MAX_NOTE, 'record bounds')
        self.sha.update(ghx.RECORD.pack(section, len(token)))
        self.sha.update(token)

    def digest(self, meta, stream, end):
        # One footer binds ordered records, normalized metadata and every coded byte.
        sha = self.sha.copy()
        sha.update(meta)
        stream.seek(0)
        while end:
            data = stream.read(min(end, 1 << 20))
            require(data, 'short archive')
            sha.update(data)
            end -= len(data)
        return sha.digest()

    def report(self, timestamps, size):
        return dict(notes=self.count, record_bytes=self.size, record_sha256=self.sha.hexdigest(),
                    timestamps=timestamps, archive_bytes=size)


def _skeleton(source, emit):
    """Write normalized metadata incrementally. Never retain all source sections."""
    stream = ghx.JSONStream(source)
    budget = ghx.manifest_budget()
    meta = bytearray()

    def put(data):
        require(len(data) <= budget - len(meta), 'metadata budget')
        meta.extend(data)

    def obj(level, index=None):
        put(b'{')
        first = True

        def member(key):
            nonlocal first
            if not first:
                put(b',')
            first = False
            put(ghx.encode_json(key).encode('utf-8'))
            put(b':')
            if level == 0 and key == 'song':
                obj(1)
            elif level == 1 and key == 'notes':
                def section(i):
                    if i:
                        put(b',')
                    obj(2, i)
                put(b'[')
                stream.array(section)
                put(b']')
            elif level == 2 and key == 'sectionNotes':
                def note(_):
                    value, text = stream.value(ghx.MAX_NOTE, with_text=True)
                    ghx.validate_note(value)
                    emit(index, value, text)
                put(b'[]')
                stream.array(note)
            else:
                value = stream.value(budget - len(meta))
                wr_list.metadata({key: value})
                put(ghx.encode_json(value).encode('utf-8'))

        # JSONStream.object still enforces unique keys. Its member callback
        # returns None so completed subtrees are released immediately.
        keys = stream.object(member)
        if level == 0:
            require('song' in keys, 'missing song')
        if level == 1:
            require('notes' in keys, 'missing song.notes')
        put(b'}')

    obj(0)
    require(not stream.peek(), 'trailing JSON')
    return bytes(meta)


def _scan(source, max_notes, max_bytes, writer=None):
    audit = _Audit(max_notes, max_bytes)
    identity = signature_path(source)

    def emit(section, note, text):
        token = text.encode('utf-8')
        audit.add(section, note, token)
        if writer is not None:
            writer.add(section, note, token)

    with open(source, encoding='utf-8', newline='') as f:
        require(identity == signature_fd(f.fileno()), 'source changed')
        meta = _skeleton(f, emit)
        require(identity == signature_fd(f.fileno()) == signature_path(source), 'source changed')
    require(audit.count, 'empty chart')
    return audit, meta, identity


def _records(coder, audit, sections, chords):
    section = previous = delta = 0
    while audit.count < audit.max_notes:
        section += _get(coder, SECTION)
        require(section < len(sections) and 'sectionNotes' in sections[section], 'section bounds')
        first = coder.byte(MASK) if chords else coder.byte(TAG, mask=0)
        mask = first if chords else (1 << (first & 7) if first else 0)
        if mask:
            scale = coder.byte(PRECISION)
            require(scale <= 16, 'invalid scale')
            unit = 10**(16 - scale)
            value = _get(coder, CLOCK)
            residual = -(value // 2) - 1 if value & 1 else value // 2
            ticks = ((previous + delta) // unit + residual) * unit
            delta, previous = ticks - previous, ticks
            time = _time(ticks, scale)
            lanes = [lane for lane in range(8) if mask & (1 << lane)]
        seen = group_bytes = 0
        for index in range(GROUP):
            require(audit.count < audit.max_notes, 'unfinished chord')
            remaining = audit.max_bytes - audit.size - ghx.RECORD.size
            if mask:
                tag = coder.byte(TAG, mask=mask) if chords else first
                require(tag < 48, 'unknown tag')
                if chords:
                    require((tag & 7) < len(lanes), 'invalid lane rank')
                    lane = lanes[tag & 7]
                else:
                    lane = tag & 7
                seen |= 1 << lane
                prefix = b'[' + time + b',' + bytes([48 + lane]) + b','
                if tag & 16:
                    tail = _read_blob(coder, TAIL, remaining - len(prefix))
                elif tag & 32:
                    sustain = _get(coder, HOLD)
                    require(0 < sustain < 10**18, 'invalid integer sustain')
                    tail = str(sustain).encode('ascii') + b']'
                else:
                    tail = b'0]'
                token = prefix + tail
                last = bool(tag & 8)
                require(chords or last, 'chord in rows mode')
            else:
                token = _read_blob(coder, LITERAL, remaining)
                last = True
            group_bytes += len(token)
            require(group_bytes <= ghx.MAX_NOTE, 'chord budget')
            note = ghx.decode_json(token)
            ghx.validate_note(note)
            audit.add(section, note, token)
            coder.occurrence(note[1])
            yield section, token, last
            if last:
                require(seen == mask, 'unused mask bit')
                break
        else:
            raise ValueError('GHCM: missing final tag')


@contextmanager
def _fresh(destination):
    path = Path(destination)
    if os.path.lexists(path):
        raise FileExistsError(path)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix='.ghcm-')
    try:
        with os.fdopen(fd, 'w+b') as out:
            yield out
        os.link(name, path)  # exclusive publication even if a concurrent writer won
    finally:
        os.unlink(name)


def _decode(stream, max_notes, max_bytes, out=None):
    def byte():
        data = stream.read(1)
        require(data, 'truncated header')
        return data[0]

    stream.seek(0)
    require(stream.read(len(MAGIC)) == MAGIC, 'unknown version')
    flags = byte()
    require(flags < 4, 'unknown flags')
    count, size, n = (_integer(byte) for _ in range(3))
    require(0 < count <= max_notes and 15 * count <= size <= max_bytes, 'record budget')
    require(0 < n <= ghx.manifest_budget(), 'metadata budget')
    audit = _Audit(count, size)
    coder = Coder(stream, reading=True, mixed=bool(flags & 2))
    meta = metadata.decode(bytes(coder.byte(META) for _ in range(n)), ghx.manifest_budget())
    chart = ghx.decode_json(meta)
    sections = ghx.sections_of(chart)
    wr_list.chart_events(chart)
    timestamps = 0

    def records():
        nonlocal timestamps
        for section, token, last in _records(coder, audit, sections, flags & 1):
            timestamps += last
            yield section, token

    if out is None:
        for _ in records():
            pass
    else:
        ghx.write_chart(chart, records(), lambda s: out.write(s.encode('utf-8')), out.write)
    require(audit.count == count and audit.size == size, 'record size mismatch')
    coder.finish()
    end = stream.tell()
    footer = stream.read(32)
    require(len(footer) == 32 and not stream.read(1), 'archive extent')
    require(audit.digest(meta, stream, end) == footer, 'digest mismatch')
    report = audit.report(timestamps, end + 32)
    report.update(layout='chords' if flags & 1 else 'rows', model='mix' if flags & 2 else 'order0')
    return report, meta


def pack(source, destination, *, chords=None, mixed=True,
         max_notes=ghx.DEFAULT_LIMIT, max_bytes=MAX_RAW):
    ghx.distinct(source, destination)
    wr_list.check_source(source)
    if os.path.lexists(destination):
        raise FileExistsError(destination)
    if chords is None:
        # Keep the smaller complete archive. No concatenation, hybrid wire
        # format or silent fallback to a different file type.
        identity = signature_path(source)
        with tempfile.TemporaryDirectory(dir=Path(destination).parent) as tmp:
            choices = []
            for use_masks in (False, True):
                candidate = Path(tmp) / ('chords.ghcm' if use_masks else 'rows.ghcm')
                report = pack(source, candidate, chords=use_masks, mixed=mixed,
                              max_notes=max_notes, max_bytes=max_bytes)
                require(identity == signature_path(source), 'source changed during search')
                choices.append((report['archive_bytes'], use_masks, candidate, report))
            _, _, best, result = min(choices)
            os.link(best, destination)
            return result
    expected, meta, identity = _scan(source, max_notes, max_bytes)
    tokens = metadata.encode(meta)
    with _fresh(destination) as out:
        out.write(MAGIC + bytes([int(chords) + 2 * int(mixed)]))
        for value in (expected.count, expected.size, len(tokens)):
            out.write(bytes(_varint(value)))
        coder = Coder(out, mixed=mixed)
        for token in tokens:
            coder.byte(META, token)
        writer = _Writer(coder, chords)
        actual, second, current = _scan(source, max_notes, max_bytes, writer)
        require(identity == current and second == meta and actual.sha.digest() == expected.sha.digest(),
                'source changed between passes')
        writer.flush()
        coder.finish()
        end = out.tell()
        digest = expected.digest(meta, out, end)
        out.write(digest)
        report, restored = _decode(out, max_notes, max_bytes)
        reference = expected.report(writer.timestamps, end + 32)
        require(all(report[k] == v for k, v in reference.items()) and restored == meta,
                'round trip differs from source')
        require(identity == signature_path(source), 'source changed before publication')
        return report


@contextmanager
def _stable(archive):
    identity = signature_path(archive)
    with open(archive, 'rb') as stream:
        require(identity == signature_fd(stream.fileno()), 'archive changed')
        yield stream
        require(identity == signature_fd(stream.fileno()) == signature_path(archive), 'archive changed')


def verify(archive, source=None, *, max_notes=ghx.DEFAULT_LIMIT, max_bytes=MAX_RAW):
    with _stable(archive) as stream:
        report, meta = _decode(stream, max_notes, max_bytes)
    if source is not None:
        original, skeleton, _ = _scan(source, max_notes, max_bytes)
        require(skeleton == meta and original.sha.hexdigest() == report['record_sha256'],
                'ordered records or metadata differ from source')
    return report


def unpack(archive, destination, *, max_notes=ghx.DEFAULT_LIMIT, max_bytes=MAX_RAW):
    ghx.distinct(archive, destination)
    with _fresh(destination) as out, _stable(archive) as stream:
        return _decode(stream, max_notes, max_bytes, out)[0]


def to_ghx(archive, destination, *, profile='max', max_notes=ghx.DEFAULT_LIMIT, max_bytes=MAX_RAW):
    """Restore a standard indexed GHX with the original physical note arrays."""
    import ghx_paged
    import validate_paged

    ghx.distinct(archive, destination)
    if os.path.lexists(destination):
        raise FileExistsError(destination)
    with tempfile.TemporaryDirectory(dir=Path(destination).parent) as tmp:
        source, game = Path(tmp) / 'chart.json', Path(tmp) / 'game.ghx'
        report = unpack(archive, source, max_notes=max_notes, max_bytes=max_bytes)
        ghx_paged.pack(source, game, profile, indexed=True, max_notes=max_notes,
                       compact_blocks=True, reuse_identical_blocks=False, raw_notes=True)
        result = validate_paged.validate(game, max_notes)
        require(result['actual_notes'] == report['notes'] and
                result['record_sha256'] == report['record_sha256'], 'game chart mismatch')
        report['ghx_bytes'] = game.stat().st_size
        os.link(game, destination)
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    for command in ('pack', 'verify', 'unpack', 'to-ghx'):
        p = sub.add_parser(command)
        p.add_argument('input')
        if command == 'verify':
            p.add_argument('--source')
        else:
            p.add_argument('output')
        if command == 'pack':
            p.add_argument('--layout', choices=('auto', 'rows', 'chords'), default='auto')
            p.add_argument('--model', choices=('order0', 'mix'), default='mix')
        if command == 'to-ghx':
            p.add_argument('--profile', choices=('fast', 'balanced', 'max', 'absolute'), default='max')
        p.add_argument('--max-notes', type=int, default=ghx.DEFAULT_LIMIT)
        p.add_argument('--max-bytes', type=int, default=MAX_RAW)
    a = parser.parse_args()
    limits = dict(max_notes=a.max_notes, max_bytes=a.max_bytes)
    try:
        if a.command == 'pack':
            layout = {'rows': False, 'chords': True, 'auto': None}[a.layout]
            result = pack(a.input, a.output, chords=layout, mixed=a.model == 'mix', **limits)
        elif a.command == 'to-ghx':
            result = to_ghx(a.input, a.output, profile=a.profile, **limits)
        elif a.command == 'unpack':
            result = unpack(a.input, a.output, **limits)
        else:
            result = verify(a.input, a.source, **limits)
    except (ValueError, OSError, OverflowError) as error:
        parser.error(ascii(str(error)))
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
