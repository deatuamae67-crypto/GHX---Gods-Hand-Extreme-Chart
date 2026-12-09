"""Verify native temporal search against exact Decimal filtering of explicit rows."""
import argparse
from decimal import Decimal
from pathlib import Path
import random
import struct
import subprocess
import tempfile
import zlib

from native_conformance import archive


def encode_rows(rows):
    return b"".join(struct.pack("<II", section, len(note))+note for section, note in rows)


def timestamp(note):
    return Decimal(note.split(b",",1)[0][1:].decode())


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary",type=Path)
    parser.add_argument("api_test",type=Path)
    args=parser.parse_args()
    binary=str(args.binary.resolve())
    def run(*cmd,ok=True):
        p=subprocess.run([binary,*map(str,cmd)],capture_output=True,timeout=60)
        if (p.returncode==0)!=ok:
            raise AssertionError((cmd,p.returncode,p.stderr.decode(errors="replace")))
        return p.stdout
    def write(path,groups):
        blocks=[]
        for i,rows in enumerate(groups):
            data=encode_rows(rows)
            codec=0 if i%2==0 else 1
            blocks.append((codec,data,zlib.compress(data) if codec else data,len(rows)))
        path.write_bytes(archive(blocks))
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/"temporal.ghx"
        groups=[
            [(0,b"[20,0,0]"),(0,b"[1.234567890123456789,3,0]"),(0,b"[1.234567890123456789,3,0]")],
            [(0,b"[-0.00,2,0]"),(0,b"[0e100,2,0]"),(0,b"[-1e-10,1,0]")],
            [(1,b"[100,0,0]"),(1,b"[1.234567890123456790,1,0]"),(1,b"[-10,0,0]")],
            [(1,b"[12,1,0]"),(1,b"[10,2,0]"),(1,b"[999,3,0]")]
        ]
        write(path,groups)
        subprocess.run([str(args.api_test.resolve()),str(path)],check=True,timeout=60)
        rows=[row for group in groups for row in group]
        bounds=[("-100","1000"),("0","0.1"),("-0.00","0e100"),
                ("1.234567890123456789","1.234567890123456790"),
                ("-1e-10","0"),("10","20"),("1000","2000")]
        for lo,hi in bounds:
            expected=encode_rows([(s,n) for s,n in rows if Decimal(lo)<=timestamp(n)<Decimal(hi)])
            assert run("range",path,lo,hi)==expected,(lo,hi)
        run("range",path,"2","1",ok=False)
        run("range",path,"NaN","1",ok=False)
        run("range",path,"0","1000","--max-notes",11,ok=False)
        # Randomized disordered blocks, exact decimal boundaries, duplicates.
        rng=random.Random(921)
        rows=[]
        for i in range(240):
            t=Decimal(rng.randrange(-10000,10000)).scaleb(-3)
            row=(i//120, f"[{t},{i%8},0]".encode())
            rows.append(row)
        rows[1]=rows[0]; rows[121]=rows[120]
        write(path,[rows[i:i+15] for i in range(0,len(rows),15)])
        for _ in range(30):
            lo,hi=sorted([Decimal(rng.randrange(-12000,12000)).scaleb(-3) for _ in range(2)])
            expected=encode_rows([(s,n) for s,n in rows if lo<=timestamp(n)<hi])
            assert run("range",path,str(lo),str(hi))==expected,(lo,hi)
        # Reject corruption in a block outside the requested interval: index
        # construction must validate the entire archive before trusting bounds.
        broken=bytearray(path.read_bytes()); broken[8+20]^=1
        path.write_bytes(broken)
        run("range",path,"1000","2000",ok=False)
        path.write_bytes(archive([]))
        assert run("range",path,"-1","1")==b""
    print("temporal cross-language conformance passed (37 exact ranges + rejection cases)",flush=True)


if __name__=="__main__":
    main()
