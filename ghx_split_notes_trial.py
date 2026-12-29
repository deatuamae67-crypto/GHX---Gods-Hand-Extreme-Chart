"""Experimental fixed-width note schema inside GXT2. Not GHXB wire data.

One schema marker followed by five uint64 words per note. Timestamp and
duration are opaque bit patterns. Section and type IDs refer to external
metadata. No sorting, stack expansion, deduplication or rounding.
"""
from contextlib import contextmanager
from itertools import islice
from struct import Struct
from typing import NamedTuple
from zipfile import ZipFile, ZIP_STORED

from ghx_split_container_trial import open_container, write_container
from ghx_split_verify_records import verify_records

MARKER = int.from_bytes(b"GXNOTES1", "little")
ROW = Struct("<5Q")
WIDTH = ROW.size // 8


class Note(NamedTuple):
    time_bits: int
    lane: int
    duration_bits: int
    section: int
    type_id: int


def _bounded(notes, limit):
    if type(limit) is not int or limit < 0:
        raise ValueError("invalid note limit")
    for ordinal, note in enumerate(notes):
        if ordinal >= limit:
            raise ValueError("note limit exceeded")
        if type(note) is not Note or any(type(v) is not int or not 0 <= v < 2**64 for v in note):
            raise ValueError("expected five unsigned 64-bit fields")
        yield note


def write_notes(stream, notes, *, max_notes, block_notes=256, workers=1):
    if type(block_notes) is not int or not 1 <= block_notes <= 65536 // WIDTH:
        raise ValueError("invalid note block size")

    def words():
        yield MARKER
        for note in _bounded(notes, max_notes):
            yield from note

    write_container(stream, words(), block_words=WIDTH * block_notes, workers=workers)


class Notes:
    def __init__(self, stream, *, max_notes, cache_words=4096):
        words = open_container(stream, cache_words=cache_words)
        count, tail = divmod(words.count - 1, WIDTH)
        if type(max_notes) is not int or not 0 <= count <= max_notes or tail:
            raise ValueError("invalid note dimensions")
        if words[0] != MARKER:
            raise ValueError("wrong schema")
        self.count = count
        self._words = words

    def __getitem__(self, ordinal):
        if type(ordinal) is not int or not 0 <= ordinal < self.count:
            raise IndexError("invalid note ordinal")
        start = 1 + WIDTH * ordinal
        return Note(*(self._words[start + i] for i in range(WIDTH)))

    def scan(self, *, workers=1):
        words = iter(self._words.iter_words(workers=workers,
                                            backend="serial" if workers == 1 else "process"))
        if next(words, None) != MARKER:
            raise ValueError("wrong schema")
        for _ in range(self.count):
            row = tuple(islice(words, WIDTH))
            if len(row) != WIDTH:
                raise ValueError("short record")
            yield Note(*row)
        if next(words, None) is not None:
            raise ValueError("unexpected trailing data")

    def verify(self, source):
        return verify_records((ROW.pack(*n) for n in _bounded(source, self.count)),
                              (ROW.pack(*n) for n in self.scan()),
                              max_records=self.count, max_record_bytes=ROW.size)


@contextmanager
def archive_notes(path, member, *, max_bytes, max_notes, cache_words=4096):
    """Use stored members only to avoid replaying DEFLATE on random seeks."""
    with ZipFile(path) as archive:
        matches = [z for z in archive.infolist() if z.filename == member]
        if len(matches) != 1:
            raise ValueError("missing or ambiguous member")
        info = matches[0]
        if info.compress_type != ZIP_STORED or info.file_size > max_bytes or info.is_dir():
            raise ValueError("expected bounded stored member")
        with archive.open(info) as stream:
            yield Notes(stream, max_notes=max_notes, cache_words=cache_words)
