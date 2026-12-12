"""Bounded three/four-layer generic compression size experiment.

Not a GHE storage mode. Hypothetical framing is counted, never published
as a chart component. All transforms operate on complete ordinary bytes.
"""
from dataclasses import dataclass
import tuned_explicit_compression as tuned

MAX_BYTES = 98304
MAX_DEPTH = 4


@dataclass(frozen=True)
class Trial:
    codecs: tuple
    sizes: tuple
    body: bytes

    @property
    def footprint(self):
        n = len(self.codecs)
        # Existing raw/single: mode byte; existing pair: mode + u32.
        # Hypothetical deep: escape mode, depth, n codec bytes,
        # and n-1 u32 intermediate extents, followed by final stream.
        return len(self.body) + (1 if n < 2 else 5 if n == 2 else 2+n+4*(n-1))


def inverse(trial, size, codecs):
    n = len(trial.codecs)
    if not (1 <= size <= MAX_BYTES and 0 <= n <= MAX_DEPTH and len(trial.sizes) == n):
        raise ValueError('trial extent')
    if not n:
        if len(trial.body) != size: raise ValueError('raw extent')
        return trial.body
    if trial.sizes[0] != size or any(m not in codecs.CODECS for m in trial.codecs):
        raise ValueError('trial codec/extent')
    if any(a == b for a,b in zip(trial.codecs,trial.codecs[1:])):
        raise ValueError('adjacent codec repetition')
    extents = trial.sizes + (len(trial.body),)
    if not all(0 < b < a <= MAX_BYTES for a,b in zip(extents,extents[1:])):
        raise ValueError('nonshrinking extent')
    data = trial.body
    for mode, extent in reversed(tuple(zip(trial.codecs,trial.sizes))):
        data = codecs.decode_single(mode,data,extent)
        if len(data) != extent: raise ValueError('layer extent')
    return data


def baseline_trial(raw, codecs):
    mode, body = tuned.select(raw, codecs)
    if mode == 0: return Trial((),(),body)
    if mode in codecs.CODECS: return Trial((mode,),(len(raw),),body)
    return Trial((mode&15,mode>>4),(len(raw),int.from_bytes(body[:4],'little')),body[4:])


def search(raw, codecs, max_depth=MAX_DEPTH):
    """Try default and tuned-best first streams; default outer settings.

    Search all chains of distinct adjacent modes, retaining only steps
    that shrink their complete framed representation. Compare deep chains
    with the best measured one/two-layer output, not merely a weak base.
    Count each trial, verify each improvement by exact generic inversion.
    """
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_BYTES or type(max_depth) is not int or not 2 <= max_depth <= MAX_DEPTH:
        raise ValueError('search bounds')
    baseline = baseline_trial(raw, codecs)
    best = baseline
    counts = [0]*max_depth; shrinking = [0]*max_depth
    best_depth = [None]*max_depth
    verified_deep = 0
    def offer(t):
        nonlocal best, verified_deep
        depth = len(t.codecs)
        shrinking[depth-1] += 1
        prev = best_depth[depth-1]
        if prev is None or t.footprint < prev: best_depth[depth-1] = t.footprint
        if depth >= 3 or t.footprint < best.footprint:
            if inverse(t,len(raw),codecs) != raw: raise ValueError('chain inverse mismatch')
            if depth >= 3: verified_deep += 1
        if t.footprint < best.footprint:
            best = t
    def extend(t):
        if len(t.codecs) == max_depth: return
        for mode in codecs.CODECS:
            if mode == t.codecs[-1]: continue
            body = codecs.encode_single(mode,t.body)
            nxt = Trial(t.codecs+(mode,),t.sizes+(len(t.body),),body)
            counts[len(nxt.codecs)-1] += 1
            if nxt.footprint < t.footprint:
                offer(nxt); extend(nxt)
    for mode in codecs.CODECS:
        default = codecs.encode_single(mode,raw)
        alternate = min(tuned.variants(mode,raw,codecs),key=lambda b:(len(b),b))
        for body in sorted({default,alternate},key=lambda b:(len(b),b)):
            t = Trial((mode,),(len(raw),),body)
            counts[0] += 1
            if t.footprint < len(raw)+1:
                offer(t); extend(t)
    if inverse(best,len(raw),codecs)!=raw: raise ValueError('selected inverse mismatch')
    return dict(raw_bytes=len(raw),baseline_bytes=baseline.footprint,baseline_chain=baseline.codecs,
                selected_bytes=best.footprint,selected_chain=best.codecs,
                attempts_by_depth=counts,shrinking_by_depth=shrinking,best_bytes_by_depth=best_depth,verified_deep=verified_deep)
