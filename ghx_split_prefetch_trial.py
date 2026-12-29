"""Experimental bounded parallel decoding; source reads stay on caller thread."""
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor
from collections import deque
from ghx_split_entropy_trial import decode

def decode_blocks(blocks, *, workers=2, window=4, max_block_bytes=2<<20, backend="thread"):
    if backend not in ("thread", "process", "serial"):
        raise ValueError("invalid decode backend")
    if not 1<=workers<=8 or not 1<=window<=16 or not 1<=max_block_bytes<=8<<20:
        raise ValueError("invalid prefetch limits")
    if backend == "serial":
        for block in blocks:
            if len(block)>max_block_bytes:
                raise ValueError("compressed block exceeds budget")
            yield decode(bytes(block))
        return
    pending=deque()
    source=iter(blocks)
    executor = ProcessPoolExecutor if backend == "process" else ThreadPoolExecutor
    with executor(max_workers=workers) as pool:
        try:
            for block in source:
                if len(block)>max_block_bytes:
                    raise ValueError("compressed block exceeds budget")
                pending.append(pool.submit(decode,bytes(block)))
                if len(pending)>=window:
                    yield pending.popleft().result()
            while pending:
                yield pending.popleft().result()
        finally:
            for task in pending:
                task.cancel()
