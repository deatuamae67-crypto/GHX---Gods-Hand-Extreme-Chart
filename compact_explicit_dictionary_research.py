"""GHE5: compact exact dictionary metadata; unchanged explicit ID pages."""
import hashlib
import explicit_id_profile_research as e
import extended_explicit_id_research as x
import compact_explicit_directory_research as c

MAGIC = b'GHE5'
STRIDES = c.STRIDES
FLAG = 128
require = e.require


def varint(n):
    require(0 <= n <= 0xffffffff, 'dictionary integer')
    out = bytearray()
    while n >= 128:
        out.append((n & 127) | 128); n >>= 7
    out.append(n)
    return bytes(out)


def read_var(data, pos):
    n = 0
    for j in range(5):
        require(pos < len(data), 'short dictionary integer')
        b = data[pos]; pos += 1
        require(j < 4 or b <= 15, 'dictionary integer overflow')
        n |= (b & 127) << (7*j)
        if b < 128:
            require(j == 0 or b != 0, 'noncanonical dictionary integer')
            return n, pos
    raise ValueError('dictionary integer overflow')


def prefix(a, b):
    lo, hi = 0, min(len(a), len(b))
    while lo < hi:
        mid = (lo + hi + 1)//2
        if a[:mid] == b[:mid]: lo = mid
        else: hi = mid-1
    return lo


def transform(keys, variant):
    require(variant in (0, 1), 'dictionary transform')
    out = bytearray(); previous = b''
    for key in keys:
        section = e.U32.unpack_from(key)[0]; note = key[4:]
        out += varint(section)
        if variant == 1:
            shared = prefix(previous, note)
            out += varint(shared) + varint(len(note)-shared) + note[shared:]
        else:
            out += varint(len(note)) + note
        previous = note
    return bytes(out)


def restore(data, size, k, variant):
    require(variant in (0,1) and 1 <= k <= 4096 and 9*k <= size <= e.MAX and 0 < len(data) < size, 'dictionary transform extent')
    out = bytearray(); previous = b''; pos = 0
    for _ in range(k):
        section,pos = read_var(data,pos)
        shared = 0
        if variant == 1:
            shared,pos = read_var(data,pos)
        n,pos = read_var(data,pos)
        require(shared <= len(previous) and 0 < shared+n <= e.NOTE and n <= len(data)-pos, 'dictionary note extent')
        require(8+shared+n <= size-len(out), 'dictionary raw budget')
        note = previous[:shared] + data[pos:pos+n]; pos += n
        if variant == 1:
            require(prefix(previous,note) == shared, 'noncanonical dictionary prefix')
        out += e.U32.pack(4+len(note)) + e.U32.pack(section) + note
        previous = note
    require(pos == len(data) and len(out) == size, 'dictionary termination')
    return bytes(out)


class View(c.View):
    magic = MAGIC

    def unpack_dictionary(self, mode, data, size, keys):
        if not mode & FLAG:
            return super().unpack_dictionary(mode,data,size,keys)
        codec = mode & 127
        require(len(data) > 1, 'short transformed dictionary')
        variant = data[0]; pos = 1
        require(variant in (0,1), 'dictionary transform')
        if codec:
            n,pos = read_var(data,pos)
            require(0 < n < size and 0 < len(data)-pos < n, 'transformed storage extent')
            plain = x.unpack(codec,data[pos:],n)
        else:
            plain = data[pos:]
        return restore(plain,size,keys,variant)


def select_dictionary(keys, size, initial, compressor):
    """Rank the full dictionary and both reversible metadata transforms."""
    choices = [initial]
    for variant in (0,1):
        plain = transform(keys,variant)
        if len(plain) >= size: continue
        choices.append((FLAG,bytes((variant,))+plain))
        mode,body = compressor(plain)
        if mode:
            choices.append((FLAG|mode,bytes((variant,))+varint(len(plain))+body))
    return min(choices,key=lambda p:(len(p[1]),p[0],p[1]))



def compact(wire, expected, *, compressor=None):
    if compressor is None: compressor = x.stored
    parent = c.View(wire,expected)
    fields = list(e.HEAD.unpack_from(wire)); size,stored = fields[6:8]
    start = e.HEAD.size+stored
    mode,body = select_dictionary(parent.keys, size, (fields[2],wire[e.HEAD.size:start]), compressor)
    fields[0] = MAGIC; fields[2] = mode; fields[7] = len(body)
    result = e.HEAD.pack(*fields)+body+wire[start:]
    v = View(result,expected)
    require(v.keys == parent.keys and v.data == parent.data and v.directory == parent.directory,'dictionary transform identity')
    return result


def decode(wire,expected):
    return e.decode_view(View(wire,expected))


def candidates(raw,strides=STRIDES):
    digest = hashlib.sha256(raw).digest(); result=[]
    for parent,meta in c.candidates(raw,strides):
        wire = compact(parent,len(raw)); v=View(wire,len(raw)); v.verify(digest)
        require(decode(wire,len(raw)) == raw,'inverse mismatch')
        require(len(wire)<=len(parent),'dictionary size regression')
        result.append((wire,dict(v.audit(),stride=v.stride,distinct=len(v.keys),parent_bytes=len(parent),parent_dictionary_bytes=meta['dictionary_bytes'])))
    return result
