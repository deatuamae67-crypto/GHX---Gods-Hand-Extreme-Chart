"""Experimental ZIP bundle of explicit GXT2 notes and exact JSON bytes.

Section is a zero-based sections.json index. Type zero is the default;
positive IDs are one-based indexes in types.json. No GHXB conversion.
"""
import json
from contextlib import contextmanager
from tempfile import SpooledTemporaryFile
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from ghx_split_notes_trial import Note, Notes, write_notes

NOTES = "GXNOTES1.gxt"
REQUIRED = {"sections.json", "types.json"}
ALLOWED = REQUIRED | {"song.json", "stage.json", "chart.json", "events.json"}
MAX_META = 8 << 20


def _invalid(token):
    raise ValueError("invalid JSON number")


def _dimensions(meta):
    if not REQUIRED <= set(meta) <= ALLOWED:
        raise ValueError("invalid metadata names")
    if any(type(data) is not bytes for data in meta.values()) or sum(map(len, meta.values())) > MAX_META:
        raise ValueError("invalid metadata size or type")
    sizes = {}
    for name, data in meta.items():
        value = json.loads(data.decode("utf-8"), parse_constant=_invalid)
        if name in REQUIRED:
            if type(value) is not list:
                raise ValueError("expected metadata array")
            sizes[name] = len(value)
    return sizes["sections.json"], sizes["types.json"]


def _checked(note, dims):
    if type(note) is not Note or not 0 <= note.section < dims[0] or not 0 <= note.type_id <= dims[1]:
        raise ValueError("invalid section or type reference")
    return note


def write_bundle(stream, metadata, source, *, max_notes, block_notes=256):
    """Write to a seekable output after checking all source references."""
    meta = dict(metadata)
    dims = _dimensions(meta)
    with SpooledTemporaryFile(max_size=4 << 20) as tmp:
        write_notes(tmp, (_checked(n, dims) for n in source),
                    max_notes=max_notes, block_notes=block_notes)
        tmp.seek(0)
        stream.seek(0)
        stream.truncate()
        with ZipFile(stream, "w") as archive:
            for name in sorted(meta):
                archive.writestr(ZipInfo(name), meta[name], compress_type=ZIP_DEFLATED)
            with archive.open(ZipInfo(NOTES), "w", force_zip64=True) as out:
                while chunk := tmp.read(65536):
                    out.write(chunk)


class Bundle:
    def __init__(self, metadata, notes):
        self._dims = _dimensions(metadata)
        self._meta = metadata
        self._notes = notes
        self.count = notes.count

    @property
    def metadata(self):
        return self._meta.copy()

    def __getitem__(self, index):
        return _checked(self._notes[index], self._dims)

    def scan(self):
        for note in self._notes.scan():
            yield _checked(note, self._dims)

    def verify(self, metadata, source):
        if self._meta != metadata:
            raise ValueError("metadata mismatch")
        return self._notes.verify(_checked(n, self._dims) for n in source)


@contextmanager
def open_bundle(stream, *, max_notes, max_bytes, cache_words=4096):
    """Bound uncompressed member bytes. Validate note references on access."""
    with ZipFile(stream) as archive:
        entries = archive.infolist()
        names = {e.filename for e in entries}
        if (len(entries) != len(names) or NOTES not in names or
                not REQUIRED <= names - {NOTES} <= ALLOWED):
            raise ValueError("missing, duplicate or unknown member")
        if (sum(e.file_size for e in entries) > max_bytes or
                sum(e.file_size for e in entries if e.filename != NOTES) > MAX_META):
            raise ValueError("bundle exceeds byte budget")
        if archive.getinfo(NOTES).compress_type != ZIP_STORED or any(
                e.compress_type not in (ZIP_STORED, ZIP_DEFLATED) or e.flag_bits & 1 for e in entries):
            raise ValueError("unsupported ZIP encoding")
        metadata = {k: archive.read(k) for k in names - {NOTES}}
        with archive.open(NOTES) as member:
            yield Bundle(metadata, Notes(member, max_notes=max_notes, cache_words=cache_words))
