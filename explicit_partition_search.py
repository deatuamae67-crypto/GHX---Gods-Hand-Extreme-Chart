"""Bounded deterministic policy grid; no note grammar or decoder change."""
from dataclasses import dataclass
import explicit_block_partition as p

MAX_POLICIES = 8


@dataclass(frozen=True)
class Policy:
    merge: bool = False
    target: int = p.DEFAULT_TARGET
    keys: int = p.MAX_KEYS

    def __post_init__(self):
        p.require(type(self.merge) is bool, 'merge policy')
        p.require(type(self.target) is int and 9 <= self.target <= p.DEFAULT_TARGET, 'raw target')
        p.require(type(self.keys) is int and 1 <= self.keys <= p.MAX_KEYS, 'key limit')

    def settings(self):
        return dict(merge_source_blocks=self.merge, raw_target=self.target, key_limit=self.keys)


# Baseline remains first; deterministic ties favor the earlier policy.
DEFAULT = (Policy(), Policy(True))
GRID = DEFAULT + (Policy(True, 256 << 10), Policy(True, 64 << 10),
                  Policy(True, keys=1024), Policy(True, keys=256),
                  Policy(True, 256 << 10, 1024), Policy(True, 64 << 10, 256))


def policies(items):
    p.require(isinstance(items, (list, tuple)) and 1 <= len(items) <= MAX_POLICIES, 'policy count')
    p.require(all(type(item) is Policy for item in items), 'policy type')
    p.require(len(set(items)) == len(items), 'duplicate policy')
    p.require(items[0] == DEFAULT[0], 'legacy baseline required')
    return tuple(items)


def winner(sizes):
    p.require(isinstance(sizes, (tuple, list)) and 1 <= len(sizes) <= MAX_POLICIES, 'candidate count')
    p.require(all(type(n) is int and n >= 0 for n in sizes), 'candidate size')
    return min(range(len(sizes)), key=lambda i: (sizes[i], i))
