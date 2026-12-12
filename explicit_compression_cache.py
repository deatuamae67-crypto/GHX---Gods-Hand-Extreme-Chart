"""Encoder-only bounded memoization of exact generic byte compression.

Every request returns complete component bytes for independent serialization.
No cached object reference, repeat instruction or shared page appears on wire.
"""
from collections import OrderedDict
import explicit_id_profile_research as base

DEFAULT_BYTES = 4 << 20
MAX_BYTES = 64 << 20
MAX_ENTRIES = 4096


class CompressionCache:
    def __init__(self, compressor, budget=DEFAULT_BYTES, max_entries=MAX_ENTRIES):
        base.require(type(budget) is int and 0 <= budget <= MAX_BYTES, 'cache byte budget')
        base.require(type(max_entries) is int and 1 <= max_entries <= MAX_ENTRIES, 'cache entry budget')
        self.compressor = compressor
        self.budget = budget
        self.max_entries = max_entries
        self.entries = OrderedDict()
        self.bytes = self.peak = self.hits = self.misses = self.evictions = 0

    def __call__(self, data):
        raw = bytes(data)
        if raw in self.entries:
            self.hits += 1
            self.entries.move_to_end(raw)
            return self.entries[raw]
        self.misses += 1
        mode, body = self.compressor(raw)
        result = (mode, bytes(body))
        cost = len(raw) + len(result[1])
        if self.budget and cost <= self.budget:
            while self.entries and (self.bytes + cost > self.budget or len(self.entries) >= self.max_entries):
                key, value = self.entries.popitem(last=False)
                self.bytes -= len(key) + len(value[1]); self.evictions += 1
            self.entries[raw] = result
            self.bytes += cost; self.peak = max(self.peak, self.bytes)
        return result

    def report(self):
        return dict(requests=self.hits+self.misses, hits=self.hits, misses=self.misses,
                    evictions=self.evictions, entries=len(self.entries),
                    retained_bytes=self.bytes, peak_retained_bytes=self.peak,
                    byte_budget=self.budget, entry_budget=self.max_entries)
