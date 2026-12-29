"""Incremental payload writer; caller owns stream and publication."""
from itertools import islice
from collections import deque
from concurrent.futures import ProcessPoolExecutor
from ghx_split_entropy_trial import encode
from ghx_split_offset_trial import pack_offsets, MAX_BLOCKS
from ghx_split_integrity_trial import block_digest

def _chunks(words, block_words):
    source = iter(words)
    for i in range(MAX_BLOCKS+1):
        chunk = list(islice(source, block_words))
        if not chunk:
            return
        if i == MAX_BLOCKS:
            raise ValueError("block budget exceeded")
        yield chunk

def _encoded(chunks, workers, window):
    if workers == 1:
        for chunk in chunks:
            yield len(chunk), encode(chunk)
        return
    pending = deque()
    with ProcessPoolExecutor(max_workers=workers) as pool:
        try:
            for chunk in chunks:
                pending.append((len(chunk), pool.submit(encode, chunk)))
                if len(pending) >= window:
                    count, task = pending.popleft()
                    yield count, task.result()
            while pending:
                count, task = pending.popleft()
                yield count, task.result()
        finally:
            for _, task in pending:
                task.cancel()

def write_payload(stream, words, *, block_words=1024, workers=1, window=4):
    if not 1<=block_words<=65536 or not 1<=workers<=8 or not 1<=window<=16:
        raise ValueError("invalid writer dimensions")
    lengths=[]
    hashes=bytearray()
    count=0
    encoded = _encoded(_chunks(words, block_words), workers, window)
    try:
        for size, data in encoded:
            if stream.write(data)!=len(data):
                raise OSError("short payload write")
            hashes.extend(block_digest(len(lengths),data))
            lengths.append(len(data))
            count+=size
    finally:
        encoded.close()
    return dict(count=count,block_words=block_words,payload_bytes=sum(lengths),
                directory=pack_offsets(lengths),digests=bytes(hashes))
