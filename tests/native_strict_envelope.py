"""Differential gate for the partial native GHXS v10 envelope inverse."""
import random
import subprocess
import sys
import strict_envelope_research as envelope
import strict_metadata_research as metadata
from compact_explicit_dictionary_research import varint

binary = sys.argv[1]
checks = 0

def compare(mode, arg, wire, python):
    global checks
    try:
        expected = python()
    except ValueError:
        expected = None
    r = subprocess.run([binary, mode, str(arg)], input=wire, capture_output=True, timeout=15)
    if expected is None:
        assert r.returncode != 0, (mode, arg, wire[:64], "accepted invalid input")
    else:
        assert r.returncode == 0 and r.stdout == expected, (mode, arg, wire[:64], r.stderr, r.stdout[:64], expected[:64])
    checks += 1

def syntax(data, limit):
    compare("syntax", limit, data, lambda: envelope.decode(data, limit))

def meta(data, limit):
    compare("metadata", limit, data, lambda: metadata.decode(envelope.decode(data, limit), limit))

def frame(data, paired=False):
    compare("frame", int(paired), data, lambda: envelope.expand(data, paired=paired))

for src in [*envelope._SYNTAX, bytes(range(1,256)), b'\x80\xff', '雪 São Tomé'.encode()]:
    wire = envelope.encode(src)
    syntax(wire, len(src))
    syntax(wire, len(src)-1)
for bad in (b'', b'\0', b'\0 ', b'\xff', b'{\x01{', b',\x04true', b'\x80\0'):
    syntax(bad, 1024)

for src in (b'{"song":{"notes":[{"mustHitSection":true,"sectionNotes":[]}]}}',
            '{"song":{"song":"雪","notes":[],"artist":"São Tomé"}}'.encode(),
            b'{"events":[],"format":"x","notes":[],"speed":1}',
            b'{"name":"escaped \\"song\\":","notes":[]}'):
    wire = envelope.encode(metadata.encode(src))
    meta(wire, len(src))
    meta(wire, len(src)-1)
    meta(envelope.encode(src), len(src)*2)

def numbers(*items):
    return b''.join(map(varint, items))

for mode in (0,1,128,134):
    for k,rows in ((1,1),(1,256),(3,257),(4096,4096),(4096,65537)):
        for step,stride in enumerate((256,1024,4096,16384,65536)):
            width=max(1,(k-1).bit_length())
            literal=(rows+stride-1)//stride+(rows*width+7)//8
            for sn in (literal,max(2,literal-1)):
                dr,raw=15*k,15*rows
                dn=dr-1 if mode else dr
                full=b'8'+numbers(rows,raw)+b'GHE6'+bytes((mode,step))+numbers(k,rows,dr,dn,sn)+b'xyz'+bytes(sn)
                frame(envelope.shrink(full))
                if not mode:
                    dense=envelope.shrink(full,dense=True)
                    frame(dense,True)
                    frame(dense,False)
for tag in (54,55):
    frame(bytes((tag,))+b'legacy')
for bad in (b'',b'\x1c',b'\x15',b'\xff',b'\x40',b'\x1c\x81\0\x0fabc',
            b'\x1c\x01\x08abc',b'\x1c\x01\x0fab',b'\x1c'+b'\xff'*10+b'abc',
            b'\x14\x01\x0f\x01\x0fabc',b'\x0c\x01\x0f\x02abc',
            b'\x3c\x01\x0f\x00\x0fabc',b'\x3c\x01\x0f\x80\x10abc'):
    frame(bad)
rng=random.Random(9217)
for _ in range(150):
    bad=rng.randbytes(rng.randrange(0,40))
    syntax(bad,64)
    frame(bad,bool(rng.randrange(2)))
print(f"{checks} native/Python envelope comparisons passed")
