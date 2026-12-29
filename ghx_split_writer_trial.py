"""Incremental payload writer; caller owns stream and publication."""
from itertools import islice
from ghx_split_entropy_trial import encode
from ghx_split_offset_trial import pack_offsets, MAX_BLOCKS
from ghx_split_integrity_trial import block_digest

def write_payload(stream, words, *, block_words=1024):
    if not 1<=block_words<=65536:
        raise ValueError("invalid block size")
    source=iter(words)
    lengths=[]
    hashes=bytearray()
    count=0
    while True:
        chunk=list(islice(source,block_words))
        if not chunk:
            break
        if len(lengths)>=MAX_BLOCKS:
            raise ValueError("block budget exceeded")
        data=encode(chunk)
        if stream.write(data)!=len(data):
            raise OSError("short payload write")
        hashes.extend(block_digest(len(lengths),data))
        lengths.append(len(data))
        count+=len(chunk)
    return dict(count=count,block_words=block_words,payload_bytes=sum(lengths),
                directory=pack_offsets(lengths),digests=bytes(hashes))
