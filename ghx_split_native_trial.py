"""Export an existing GXT note stream to the native GXT2 subset."""
from ghx_split_entropy_trial import decode
from ghx_split_container_trial import HEADER, MAGIC
from ghx_split_integrity_trial import block_digest
from ghx_split_notes_trial import Notes
from ghx_split_offset_trial import pack_offsets
from ghx_split_transform_trial import choose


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
        values = words._validate(i, decode(data))
        if data[0] != 0:
            data = b"\0" + choose(values)
        put(data)
        lengths.append(len(data))
        hashes.extend(block_digest(i, data))
    directory = b"\0" + pack_offsets(lengths)
    put(directory)
    put(hashes)
    end = target.tell()
    target.seek(0)
    put(HEADER.pack(MAGIC, words.block_words, words.count, sum(lengths), len(directory)))
    target.truncate(end)
    target.seek(end)
    return notes.count
