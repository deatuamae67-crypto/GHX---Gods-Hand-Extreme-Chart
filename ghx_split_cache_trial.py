"""Bounded decoded-word LRU cache; budget excludes Python object overhead."""
from collections import OrderedDict
from array import array

class WordCache:
    def __init__(self, max_words):
        if not isinstance(max_words,int) or max_words < 1:
            raise ValueError("invalid cache budget")
        self.max_words = max_words
        self.words = 0
        self.entries = OrderedDict()

    def get(self, key, loader):
        if key in self.entries:
            self.entries.move_to_end(key)
            return memoryview(self.entries[key]).toreadonly()
        value = array('Q', loader(key))
        if len(value) > self.max_words:
            return memoryview(value).toreadonly()
        while self.entries and (self.words + len(value) > self.max_words or len(self.entries) >= self.max_words):
            _, old = self.entries.popitem(last=False)
            self.words -= len(old)
        self.entries[key] = value
        self.words += len(value)
        return value

    def clear(self):
        self.entries.clear()
        self.words = 0
