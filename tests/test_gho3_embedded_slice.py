"""Physical bounded slice tests: synthetic locator metadata, not note archives."""
import hashlib
import io
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import compact_global_ordinal_research as g
from compact_global_ordinal_benchmark import points
from ordinal_slice import Slice


def fixture():
    counts=[1,255,1,8192,17,65536,1,4096]
    total=sum(counts)
    items=list(points(counts,256))
    return total,counts,items


def exercise(offset,binary=None):
    total,counts,items=fixture()
    binding=dict(total=total,blocks=len(counts),source_size=offset,
                 source_hash=hashlib.sha256(b'synthetic prefix').digest(),record_hash=hashlib.sha256(b'synthetic records').digest())
    out=io.BytesIO();g.write_index(out,items,stride=256,**binding)
    wire=out.getvalue();trailer=struct.pack('<4sIQQ',b'GHXO',6,offset,len(wire))
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'embedded';expected=Path(tmp)/'expected'
        with path.open('wb') as f:
            f.seek(offset);f.write(wire);f.write(trailer)
        s=Slice(path,offset,len(wire))
        try:
            v=g.View(s,len(wire));v.verify(items,**binding)
            for i,item in enumerate(items):assert v.locator(i)==g.ENTRY.unpack(item)
            s.seek(len(wire)-1);assert s.read(100)==wire[-1:];assert s.tell()==len(wire);assert s.read(1)==b''
            for bad in (-1,len(wire)+1,True):
                try:s.seek(bad)
                except ValueError:pass
                else:raise AssertionError('out of slice seek')
        finally:s.close()
        if binary is not None:
            expected.write_bytes(struct.pack('<QQQ32s32s',*(binding[k] for k in ('total','blocks','source_size','source_hash','record_hash')))+b''.join(items))
            q=(' '.join(map(str,range(len(items))))+'\n').encode()
            p=subprocess.run([str(binary),str(path),str(expected),str(offset),str(len(wire))],input=q,capture_output=True,timeout=60)
            assert p.returncode==0 and p.stdout==b''.join(items),(p.returncode,p.stderr)
        return dict(offset=offset,index_bytes=len(wire),locators=len(items),native=binary is not None,logical_file_bytes=path.stat().st_size)


class EmbeddedSlice(unittest.TestCase):
    def test_unaligned(self):
        self.assertGreater(exercise(4093)['locators'],256)

    @unittest.skipUnless(os.name=='posix','sparse file test only on POSIX')
    def test_sparse_64bit(self):
        self.assertGreater(exercise((1<<32)+4093)['offset'],1<<32)


if __name__=='__main__':
    import json
    binary=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else None
    for offset in (4093,(1<<32)+4093) if os.name=='posix' else (4093,):
        print(json.dumps(exercise(offset,binary)),flush=True)
