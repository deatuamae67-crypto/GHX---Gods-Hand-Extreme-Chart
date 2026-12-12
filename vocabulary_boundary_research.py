"""Local boundary proposals ranked by exact GHE6 framed byte lengths.

Research only: no change to the GHE/GHXO grammar. Each input record is
individually encoded. Global directory and archive overhead are excluded.
"""
from array import array
from dataclasses import dataclass
import hashlib
import explicit_block_partition as p
import compact_explicit_header_research as h

WINDOW = 256
MIN_ROWS = 1024
MAX_CUTS = 15


@dataclass(frozen=True)
class Block:
    raw: bytes
    rows: int
    wire: bytes

    @property
    def framed_bytes(self):
        return len(self.wire) + 33 + var_size(self.rows) + var_size(len(self.raw))


def var_size(n):
    return max(1, (n.bit_length() + 6) // 7)


def proposals(raw, rows):
    """Find section changes and low-overlap vocabulary anchors.

    At most 15 cuts per policy; each piece has at least 1024 rows unless
    the entire input is shorter. Window comparison uses complete keys.
    """
    p.require(type(raw) is bytes and 0 < len(raw) <= p.DEFAULT_TARGET, 'raw extent')
    p.require(type(rows) is int and 0 < rows <= len(raw)//9, 'row count')
    offsets = array('I', [0]); sections = []; turnover = []
    previous_section = None; history = []; window = []
    all_keys = set(); pos = 0; turnover_scores = []
    def propose(cuts, ordinal):
        if (len(cuts) < MAX_CUTS and ordinal - (cuts[-1] if cuts else 0) >= MIN_ROWS
                and rows - ordinal >= MIN_ROWS):
            cuts.append(ordinal)
    for i in range(rows):
        p.require(pos+8 <= len(raw), 'short record')
        section, n = p.REC.unpack_from(raw, pos); end = pos+8+n
        p.require(0 < n <= p.MAX_NOTE and end <= len(raw), 'record extent')
        if previous_section is not None and section != previous_section:
            propose(sections, i)
        previous_section = section
        key = (section, raw[pos+8:end]); all_keys.add(key)
        p.require(len(all_keys) <= p.MAX_KEYS, 'vocabulary extent')
        window.append(key); offsets.append(end); pos = end
        if (i+1) % WINDOW == 0:
            # Two full anchor windows surrounding one middle window.
            # Refine the cut inside the middle window by minimizing keys
            # absent from the respective left/right anchor vocabulary.
            current = set(window)
            if len(history) == 2:
                left = history[0][1]; middle = history[1][0]
                if 4*len(left & current) <= len(left | current):
                    cost = sum(key not in current for key in middle)
                    best_cost, cut = cost, 0
                    for j, key in enumerate(middle, 1):
                        cost += int(key not in left) - int(key not in current)
                        if cost < best_cost: best_cost, cut = cost, j
                    ordinal = i+1-2*WINDOW+cut
                    score = (len(left & current), len(left | current))
                    # Consecutive anchors may detect the same transition.
                    # Keep the strongest separation within two windows.
                    if turnover and 0 <= ordinal-turnover[-1] <= 2*WINDOW:
                        old_num,old_den = turnover_scores[-1]
                        if (score[0]*old_den < old_num*score[1]
                                and rows-ordinal >= MIN_ROWS):
                            turnover[-1] = ordinal; turnover_scores[-1] = score
                    else:
                        before = len(turnover)
                        propose(turnover, ordinal)
                        if len(turnover) > before: turnover_scores.append(score)
            history.append((window,current)); history = history[-2:]; window = []
    p.require(pos == len(raw), 'record count')
    return offsets, (('unsplit', ()), ('section', tuple(sections)), ('turnover', tuple(turnover)),
                     ('section_pairs', tuple(sections[1::2])), ('turnover_pairs', tuple(turnover[1::2])))


def choose(raw, rows, stride=65536):
    """Rank distinct local proposals; keep unsplit on a tie.

    The cache is scoped to one bounded parent; identical ordinal ranges
    are encoded only once. Every selected block has explicit ID slots.
    """
    p.require(type(stride) is int and stride in h.STRIDES, 'stride')
    offsets, proposed = proposals(raw, rows)
    cache = {}; seen = set(); trials = []; best = None
    for name, cuts in proposed:
        if cuts in seen: continue
        seen.add(cuts); blocks = []
        edges = (0,) + cuts + (rows,)
        for a,b in zip(edges, edges[1:]):
            if (a,b) not in cache:
                part = raw[offsets[a]:offsets[b]]
                candidates = h.candidates(part, (stride,))
                p.require(len(candidates) == 1, 'candidate missing')
                wire, meta = candidates[0]
                p.require(meta['explicit_ids'] == b-a and meta['logical_id_bits'] >= b-a, 'occurrence count')
                p.require(h.decode(wire, len(part)) == part, 'record inverse')
                cache[a,b] = Block(part, b-a, wire)
            blocks.append(cache[a,b])
        cost = sum(x.framed_bytes for x in blocks)
        trials.append(dict(policy=name, cuts=list(cuts), blocks=len(blocks), framed_bytes=cost))
        if best is None or cost < best[0]: best = cost, name, tuple(blocks)
    cost, name, blocks = best
    sha = hashlib.sha256()
    for block in blocks: sha.update(block.raw)
    p.require(sum(b.rows for b in blocks) == rows and sha.digest() == hashlib.sha256(raw).digest(), 'source identity')
    return blocks, dict(policy=name, framed_bytes=cost, trials=trials, encoded_ranges=len(cache))
