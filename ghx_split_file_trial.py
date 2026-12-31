"""Read independent entropy blocks using a validated external directory."""
from ghx_split_offset_trial import OffsetDirectory
from ghx_split_index_selector import open_directory
from ghx_split_cache_trial import WordCache
from ghx_split_entropy_trial import decode
from ghx_split_integrity_trial import verify_block
from ghx_split_prefetch_trial import decode_blocks

class FileWords:
    def __init__(self, stream, directory, *, payload_start, payload_bytes,
                 count, block_words, cache_words=4096, max_block_bytes=2<<20, digests=None, adaptive_directory=False):
        if not 1<=block_words<=65536 or count<0 or payload_start<0 or not 1<=max_block_bytes<=8<<20:
            raise ValueError("invalid reader dimensions")
        self.directory=(open_directory(directory,payload_bytes) if adaptive_directory
                        else OffsetDirectory(directory,payload_bytes))
        if self.directory.count!=(count+block_words-1)//block_words:
            raise ValueError("directory count mismatch")
        self.digests = None if digests is None else bytes(digests)
        if self.digests is not None and len(self.digests)!=32*self.directory.count:
            raise ValueError("invalid digest directory")
        self.stream=stream
        self.start=payload_start
        self.count=count
        self.block_words=block_words
        self.max_block_bytes=max_block_bytes
        self.cache=WordCache(cache_words)
        stream.seek(0,2)
        if stream.tell()<payload_start+payload_bytes:
            raise ValueError("truncated payload")

    def _read(self,block):
        offset,size=self.directory.span(block)
        if size>self.max_block_bytes:
            raise ValueError("compressed block exceeds budget")
        self.stream.seek(self.start+offset)
        data=self.stream.read(size)
        if len(data)!=size:
            raise ValueError("truncated block")
        if self.digests is not None:
            verify_block(block,data,self.digests[32*block:32*(block+1)])
        return data

    def _validate(self,block,words):
        if len(words)!=min(self.block_words,self.count-block*self.block_words):
            raise ValueError("decoded block length mismatch")
        return words

    def _load(self,block):
        return self._validate(block,decode(self._read(block)))

    def iter_words(self, *, workers=2, window=4, backend="thread"):
        """Sequential scan with bounded concurrent decoding; do not share stream concurrently."""
        blocks=(self._read(i) for i in range(self.directory.count))
        for i,words in enumerate(decode_blocks(blocks,workers=workers,window=window,
                                               max_block_bytes=self.max_block_bytes, backend=backend)):
            yield from self._validate(i,words)

    def __getitem__(self,ordinal):
        if not isinstance(ordinal,int) or not 0<=ordinal<self.count:
            raise IndexError("ordinal outside chart")
        block,local=divmod(ordinal,self.block_words)
        return self.cache.get(block,self._load)[local]

    def read_record(self, start, width):
        """Read a small fixed-width record, fetching each touched block once."""
        if (type(start) is not int or type(width) is not int or
                not 1 <= width <= 64 or not 0 <= start <= self.count - width):
            raise IndexError("invalid record span")
        block, local = divmod(start, self.block_words)
        words = self.cache.get(block, self._load)
        if local + width <= len(words):
            return words[local:local + width]
        result = list(words[local:])
        while len(result) < width:
            block += 1
            words = self.cache.get(block, self._load)
            result.extend(words[:width - len(result)])
        return result
