"""GHX1 container revision 2 temporal bounds (no note-level compression)."""
from decimal import Decimal, localcontext, MAX_EMAX, MIN_EMIN
import re

MAX_TOKEN = 1 << 20
MAX_SPAN = 4096
NUMBER = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?\Z")


class IndexLimit(ValueError):
    """A valid number exceeds the exact temporal index representation."""


def number(value):
    if type(value) not in (int, Decimal, str):
        raise ValueError("invalid index decimal")
    text = str(value)
    if len(text) > MAX_TOKEN or not NUMBER.fullmatch(text):
        raise ValueError("invalid index decimal spelling")
    exp = re.split("[eE]", text)
    if len(exp) == 2 and abs(int(exp[1])) > 1_000_000_000:
        raise IndexLimit("index exponent exceeds limit")
    return Decimal(text)


def normalized(value):
    sign, digits, exponent = value.as_tuple()
    if not value:
        return Decimal(0)
    end = len(digits)
    while digits[end-1] == 0:
        end -= 1
    return Decimal((sign, digits[:end], exponent+len(digits)-end))


def endpoint(start, sustain):
    a, b = number(start), number(sustain)
    if b <= 0:
        return a
    if not a:
        return b
    a, b = normalized(a), normalized(b)
    span = max(a.adjusted(), b.adjusted()) - min(a.as_tuple().exponent, b.as_tuple().exponent) + 1
    if span > MAX_SPAN:
        raise IndexLimit("sustain endpoint exceeds exact arithmetic span")
    with localcontext() as ctx:
        ctx.prec = span+1
        ctx.Emax, ctx.Emin = MAX_EMAX, MIN_EMIN
        return a+b


class Bounds:
    def __init__(self):
        self.low = self.high = self.end = None

    def add(self, note):
        start, hold = note[0], note[2]
        # Small integer endpoints fit within the exact span. Decimal(int)
        # does not depend on the caller's context precision.
        if (type(start) is int and type(hold) is int and
                start.bit_length() <= 63 and hold.bit_length() <= 63):
            t = Decimal(start)
            end = Decimal(start + hold) if hold > 0 else t
        else:
            t = number(start)
            end = t if type(hold) is int and hold == 0 else endpoint(t, hold)
        self.low = t if self.low is None else min(self.low,t)
        self.high = t if self.high is None else max(self.high,t)
        self.end = end if self.end is None else max(self.end,end)

    def values(self):
        return [str(normalized(x)) for x in (self.low,self.high,self.end)]


def parse_entry(entry):
    if not isinstance(entry,list) or len(entry)!=3 or any(type(x) is not str for x in entry):
        raise ValueError("invalid temporal entry")
    lo,hi,end = map(number,entry)
    if lo>hi or hi>end:
        raise ValueError("invalid temporal bounds")
    return lo,hi,end
