"""Differential gate for the partial native GHXS v10 envelope inverse."""
import os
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
        assert r.returncode == 1 and not r.stdout and r.stderr, (
            mode, arg, wire[:64], "expected caught rejection without output",
            r.returncode, r.stdout[:64], r.stderr[:256])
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

# Test overlapping alternatives together, especially the shorter comma/brace
# key prefix versus the earlier, longer syntax tokens. Every pair occurs
# consecutively, allowing matches which cross the original token boundary.
pairs = b''.join(a+b for a in envelope._SYNTAX for b in envelope._SYNTAX)
syntax(envelope.encode(pairs), len(pairs))
# Multi-megabyte ordinary metadata, prefix-heavy nonmatches, and a mixed
# stream. The existing per-process timeout also guards against a return to
# scanning the full syntax table at every byte. No machine-specific speedup
# or subsecond wall-clock threshold is asserted.
for payload in (b'a' * (8 << 20), b'{,x"' * (2 << 20),
                b'plain,[]' * (1 << 20)):
    syntax(envelope.encode(payload), len(payload))
    syntax(envelope.encode(payload), len(payload)-1)
large = b'{"song":{"notes":[],"artist":"' + b'a' * (8 << 20) + b'"}}'
meta(envelope.encode(metadata.encode(large)), len(large))

# CLI-level regressions: these do not use the Python envelope oracle.
for arg in ("67108865", "18446744073709551616", "9"*100, "-1", "", "1x"):
    r = subprocess.run([binary, "syntax", arg], input=b"a", capture_output=True, timeout=15)
    assert r.returncode == 1 and not r.stdout and r.stderr, (arg, r.returncode, r.stdout, r.stderr)
    checks += 1
# A closed output pipe must not kill the process or masquerade as an
# invalid-input rejection. POSIX SIGPIPE handling is exercised explicitly.
if os.name == "posix":
    read_fd, write_fd = os.pipe()
    os.close(read_fd)
    try:
        r = subprocess.run([binary, "syntax", "1"], input=b"a",
                           stdout=write_fd, stderr=subprocess.PIPE, timeout=15)
    finally:
        os.close(write_fd)
    assert r.returncode == 2 and b"output failure" in r.stderr, (r.returncode, r.stderr)
    checks += 1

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
# Header-only admission: mirror the v10 branch of strict_storage._restored.
# Exhaust all flag combinations; binding bytes are opaque at this stage.
def header_reference(wire):
    if len(wire) != 38 or wire[:5] != b'GHXS\x0a':
        raise ValueError("header extent or magic")
    flags = wire[5]
    paired = bool(flags & 32)
    mode = (flags >> 5) & 6
    if mode not in metadata.OUTER_MODES or (paired and not flags & 16) or (flags & ~252) >= 3:
        raise ValueError("header flags")
    projection = 7 if flags & 16 else 6
    if paired:
        projection = 10 if flags & 8 else 9
    elif projection == 6:
        projection = 5 if flags & 8 else 4
    elif flags & 8:
        projection = 8
    fields = ((256,1024,4096)[flags & 3], mode, projection,
              int(bool(flags & 4)), int(paired), int(bool(flags & 8)))
    return (','.join(map(str, fields)) + '\n').encode() + wire[6:]

for flags in range(256):
    wire = b'GHXS\x0a' + bytes([flags]) + bytes(range(32))
    compare("header", 0, wire, lambda: header_reference(wire))
for wire in (b'', b'GHXS\x09'+bytes(33), b'GHXS\x0a'+bytes(32),
             b'GHXS\x0a'+bytes(34), b'GHXO\x0a'+bytes(33)):
    compare("header", 0, wire, lambda: header_reference(wire))
print(f"{checks} native/Python envelope comparisons passed")
