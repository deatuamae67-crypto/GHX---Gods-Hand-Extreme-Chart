"""Experimental in-memory ordinal index; not a production GHX container."""
from itertools import islice
from ghx_split_entropy_trial import encode, decode
from ghx_split_cache_trial import WordCache

class IndexedWords:
    def __init__(self, words, *, block_words=1024, max_blocks=4096, cache_words=None):
        if not 1 <= block_words <= 65536 or not 1 <= max_blocks <= 65536:
            raise ValueError("invalid index limits")
        self.block_words = block_words
        self.blocks = []
        self.count = 0
        self.cache = WordCache(block_words if cache_words is None else cache_words)
        source = iter(words)
        while True:
            chunk = list(islice(source, block_words))
            if not chunk:
                break
            if len(self.blocks) == max_blocks:
                raise ValueError("block budget exceeded")
            self.blocks.append(encode(chunk))
            self.count += len(chunk)

    def __len__(self):
        return self.count

    def __getitem__(self, ordinal):
        if not isinstance(ordinal,int) or not 0 <= ordinal < self.count:
            raise IndexError("ordinal outside index")
        block, local = divmod(ordinal,self.block_words)
        return self.cache.get(block, self._load)[local]

    def _load(self, block):
        words = decode(self.blocks[block])
        expected = min(self.block_words,self.count-block*self.block_words)
        if len(words) != expected:
            raise ValueError("block length mismatch")
        return words
