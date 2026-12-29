"""Validate GXT blocks and export to adaptive GXT2 without recompressing."""
from ghx_split_entropy_trial import decode
from ghx_split_container_trial import HEADER, MAGIC
from ghx_split_integrity_trial import block_digest
from ghx_split_notes_trial import Notes
from ghx_split_index_selector import encode_directory


def export_native(source, target, *, max_notes):
    """Use distinct seekable binary streams. Returns the explicit note count."""
    if source is target:
        raise ValueError("distinct streams required")
    notes = Notes(source, max_notes=max_notes)
    words = notes._words
    lengths = []
    hashes = bytearray()

    def put(data):
        if target.write(data) != len(data):
            raise OSError("short native export write")

    target.seek(0)
    put(bytes(HEADER.size))
    for i in range(words.directory.count):
        data = words._read(i)
        words._validate(i, decode(data))
        put(data)
        lengths.append(len(data))
        hashes.extend(block_digest(i, data))
    directory = encode_directory(lengths)
    put(directory)
    put(hashes)
    end = target.tell()
    target.seek(0)
    put(HEADER.pack(MAGIC, words.block_words, words.count, sum(lengths), len(directory)))
    target.truncate(end)
    target.seek(end)
    return notes.count
