"""Publish experimental word containers only after full independent readback."""
import os
import tempfile
from pathlib import Path
from struct import pack
from ghx_split_container_trial import write_container, open_container
from ghx_split_verify_records import verify_records

def publish(path, source_factory, *, max_records, block_words=1024, workers=1, window=4):
    """source_factory must return a fresh iterator over the same source."""
    if type(max_records) is not int or max_records < 0:
        raise ValueError("invalid record budget")
    path = Path(path)
    def bounded():
        for i, word in enumerate(source_factory()):
            if i >= max_records:
                raise ValueError("record budget exceeded")
            if type(word) is not int or not 0 <= word < 1<<64:
                raise ValueError("invalid word")
            yield word
    fd, temporary = tempfile.mkstemp(prefix=".ghx-", dir=path.parent)
    try:
        with os.fdopen(fd, "w+b") as stream:
            write_container(stream, bounded(), block_words=block_words, workers=workers, window=window)
            stream.flush()
            reader = open_container(stream)
            result = verify_records(
                (pack("<Q", w) for w in bounded()),
                (pack("<Q", w) for w in reader.iter_words(workers=workers, window=window, backend="process" if workers>1 else "serial")),
                max_records=max_records, max_record_bytes=8)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        return result
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
