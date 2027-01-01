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
import ghx
import ghx_paged
import validate_ghx
import json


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
        indexed_fixture=Path(tmp)/"indexed-api.ghx"
        ghx.add_index(path,indexed_fixture)
        paged_fixture=Path(tmp)/"paged-api.ghx"
        ghx_paged.convert(indexed_fixture,paged_fixture,page_rows=2)
        subprocess.run([str(args.api_test.resolve()),str(path),str(indexed_fixture),str(paged_fixture)],check=True,timeout=60)
        # A duplicate straddles the first sample, with a different section
        # number and a sustain extending beyond the last timestamp.
        short = Path(tmp) / "short.ghx"
        for n in (8, 9, 127, 128, 129):
            notes = [(int(i >= 8), b"[3.50,7,500]" if i in (7, 8) else b"[%d,0,0]" % i)
                     for i in range(n)]
            write(short, [notes])
            indexed = Path(tmp) / f"indexed-{n}.ghx"
            ghx.add_index(short, indexed)
            subprocess.run([str(args.api_test.resolve()), "--short", str(indexed), str(n)],
                           check=True, timeout=60)
        # 9, 128 and 127 rows. Equal holds straddle both a sample and a block
        # boundary. The last copy belongs to a different section.
        notes = [(int(i >= 9), b"[3.50,7,500]" if 7 <= i <= 9 else b"[%d,0,0]" % i)
                 for i in range(264)]
        write(short, [notes[:9], notes[9:137], notes[137:]])
        parts = Path(tmp) / "short-parts.ghx"
        ghx.add_index(short, parts)
        subprocess.run([str(args.api_test.resolve()), "--short-parts", str(parts)],
                       check=True, timeout=60)
        # Several 128-record cache groups in one block. The third group
        # goes backwards, and a sustain crosses all the other groups.
        wide=Path(tmp)/"many-rows.ghx"
        stamps=list(range(1024))
        stamps[256:384],stamps[512:640]=stamps[512:640],stamps[256:384]
        wide_rows=[(0,b"[%d,%d,%d]"%(t,i%8,2000 if i==0 else 0))
                   for i,t in enumerate(stamps)]
        wide_rows.extend([(0,b"[500.25,2,1.5]")]*2)
        write(wide,[wide_rows])
        subprocess.run([str(args.api_test.resolve()),"--groups",str(wide)],check=True,timeout=60)
        for lo,hi in [(0,1),(255,257),(500,501),(639,800),(1000,1200),(1024,2000),(2000,2001)]:
            selected=[r for r in wide_rows if lo<=timestamp(r[1])<hi]
            assert run("range",wide,str(lo),str(hi))==encode_rows(selected)
            overlap=[]
            for row in wide_rows:
                stamp,_,hold=json.loads(row[1],parse_float=Decimal)
                if stamp<hi and (stamp>=lo or stamp+hold>lo):
                    overlap.append(row)
            assert run("overlap",wide,str(lo),str(hi))==encode_rows(overlap)
        # Mix short integers, fixed-point taps, sustains and exponent fallback
        # in one group. Include equal values with different scales, a partial
        # group and fractions on either side of integer window boundaries.
        decimals=Path(tmp)/"decimals.ghx"
        indexed_decimals=Path(tmp)/"indexed-decimals.ghx"
        series=[b"[9.99999999999999999999,0,0,null]",b"[10.0,1,0,0]",
                b"[0.01,2,0]",b"[0.010,3,0]",b"[10,4,0]",b"[11.00001,5,0]"]
        mixed=[b"[-0.001,2,0]",b"[0.02e3,1,0]",b"[3,0,18]",b"[7.25,1,2.9]",
               b"[0.001e-2,0,0]",b"[0.00000000000000000000000000000001,2,0]"]
        taps=[(0,n) for n in series*22+(mixed+series)*11+[b"[99.9,0,0,null]"]]
        write(decimals,[taps])
        ghx.add_index(decimals,indexed_decimals)
        for lo,hi in [("0","1"),("9","10"),("10","11"),("11","20"),("20","21"),
                      ("99","100"),("0.010","0.0101"),("9.99999999999999999999","10.0")]:
            expected=[row for row in taps if Decimal(lo)<=timestamp(row[1])<Decimal(hi)]
            assert run("range",indexed_decimals,lo,hi)==encode_rows(expected)
        assert run("overlap",indexed_decimals,20,21)==encode_rows(
            [row for row in taps if row[1] in (mixed[1],mixed[2])])
        rows=[row for group in groups for row in group]
        for fixture in (path, indexed_fixture, paged_fixture):
            requested = [11, 0, 3, 2, 1, 2, 6]
            assert run("note", fixture, *requested) == encode_rows([rows[i] for i in requested])
            for invalid in [(), (-1,), (1, 12), (0, "--max-notes", 11), (0, "--trusted-index")]:
                assert run("note", fixture, *invalid, ok=False) == b""
        # Cross the maximum number of one-row blocks per anchor. A large
        # last block starts off the global grid and has a partial tail.
        many = Path(tmp)/"ordinal.ghx"
        singles = [(0,b"[%d,0,0]" % (500-i)) for i in range(259)]
        physical = singles + wide_rows
        write(many, [[row] for row in singles] + [wide_rows])
        requested = [127, 128, 255, 256, 258, 259, 383, 386, 387, len(physical)-1, 0]
        assert run("note", many, *requested) == encode_rows([physical[i] for i in requested])
        # Complete byte-identical groups followed by a group that differs
        # at its very last row, and a short tail. Check counts and callbacks.
        repeated = Path(tmp)/"repeated.ghx"
        pattern = [(0,b"[0.2,0,10]"), (0,b"[2,3,0]")] * 64
        same = pattern * 3 + pattern[:-1] + [(0,b"[7,3,0]")] + pattern[:7]
        write(repeated, [same])
        subprocess.run([str(args.api_test.resolve()),"--repeated",str(repeated)],check=True,timeout=60)
        assert run("range", repeated, 0, 8) == encode_rows(same)
        assert run("range", repeated, 7, 8) == encode_rows([same[511]])
        assert run("overlap", repeated, 9, 10) == encode_rows([row for row in same if row==pattern[0]])
        assert run("note", repeated, 127, 255, 511, 518) == encode_rows([same[i] for i in (127,255,511,518)])
        bounds=[("-100","1000"),("0","0.1"),("-0.00","0e100"),
                ("1.234567890123456789","1.234567890123456790"),
                ("-1e-10","0"),("10","20"),("1000","2000")]
        for lo,hi in bounds:
            expected=encode_rows([(s,n) for s,n in rows if Decimal(lo)<=timestamp(n)<Decimal(hi)])
            assert run("range",path,lo,hi)==expected,(lo,hi)
        run("range",path,"2","1",ok=False)
        run("range",path,"NaN","1",ok=False)
        run("range",path,"0","1000","--max-notes",11,ok=False)
        # Exact integer endpoints on both sides of the short-integer path.
        for start,hold in [(0,1),(999,1),(1000,0),(10**18-1,10**18-1),
                           (10**18,10**18),(10**28,9),(-100,101)]:
            row=(0,b"[%d,0,%d]"%(start,hold))
            integers=Path(tmp)/"integer.ghx"
            write(integers,[[row]])
            end=start+hold
            at_end=run("overlap",integers,str(end),str(end+1))
            before_end=run("overlap",integers,str(end-1),str(end))
            if hold==0:
                # A tap starts at end and belongs only to the later window.
                assert at_end==encode_rows([row])
                assert before_end==b""
            else:
                assert at_end==b""
                assert before_end==encode_rows([row])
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
        # Revision 2 embeds bounds. Compare exact overlap against an independent
        # Decimal scan, including crossing zero, endpoint equality, and duplicates.
        groups=[
            [(0,b"[-100,0,100]"),(0,b"[-100,0,100.001]"),(0,b"[0,1,0]")],
            [(0,b"[1.234567890123456789,2,0.000000000000000001]"),
             (0,b"[1.234567890123456789,2,0.000000000000000001]"),
             (0,b"[1.234567890123456790,2,0]")],
            [(1,b"[100,0,-1]"),(1,b"[10,0,1000]"),(1,b"[999,0,1]")]
        ]
        rows=[row for group in groups for row in group]
        write(path,groups)
        indexed=Path(tmp)/"indexed.ghx"
        assert ghx.add_index(path,indexed)==9
        assert validate_ghx.validate(indexed)["actual_notes"]==9
        assert json.loads(run("validate",indexed))["actual_notes"]==9
        def matches(note,lo,hi,overlap):
            values=json.loads(note,parse_float=Decimal,parse_int=Decimal)
            t,d=values[:3:2]
            return lo<hi and t<hi and (t>=lo or (overlap and d>0 and t+d>lo))
        for lo,hi in [("0","0.001"),("1.234567890123456789","1.234567890123456790"),
                      ("1.234567890123456790","1.234567890123456791"),
                      ("1000","1001"),("1010","1011"),("100","101"),("0","0"),("-100","-99")]:
            for mode in ("range","overlap"):
                expected=encode_rows([(s,n) for s,n in rows if matches(n,Decimal(lo),Decimal(hi),mode=="overlap")])
                assert run(mode,indexed,lo,hi)==expected,(mode,lo,hi)
                assert run(mode,indexed,lo,hi,"--trusted-index")==expected,(mode,lo,hi,"fast")
                assert run(mode,path,lo,hi,"--trusted-index")==expected,(mode,lo,hi,"legacy fallback")
        # Authenticated revision 2 fixtures with correct time bounds.
        # Reject a section decrease inside short and summarized blocks, at
        # a group boundary, and between two individually ordered blocks.
        order_path=Path(tmp)/"sections.ghx"
        def section_archive(blocks):
            records=[]
            for ids in blocks:
                data=encode_rows([(s,b"[7,2,0]") for s in ids])
                records.append((0,data,data,len(ids)))
            raw=archive(records)
            _,off,size,_=ghx.FOOTER.unpack(raw[-ghx.FOOTER.size:])
            meta=json.loads(raw[off:off+size])
            meta["temporal"]=[["7","7","7"] for _ in blocks]
            encoded=ghx.encode_json(meta).encode()
            order_path.write_bytes(ghx.HEADER.pack(b"GHX1",2)+raw[ghx.HEADER.size:off]+encoded+
                                   ghx.FOOTER.pack(b"GHXE",off,len(encoded),ghx.digest(encoded)))
        section_archive([[0,0],[0]*128+[1,1],[1]])
        assert json.loads(run("validate",order_path))["actual_notes"]==133
        assert run("range",order_path,"100","101")==b""
        for blocks in ([[0,1,0]],[[0]*128+[1,0]],[[1]*128+[0]],[[0,1],[0,1]]):
            section_archive(blocks)
            run("records",order_path,ok=False)
            run("validate",order_path,ok=False)
            run("range",order_path,"100","101",ok=False)
        print("verified intra-block and inter-block section order OK",flush=True)
        # A bad hash in an unrelated block is rejected by verified opening,
        # but trusted opening may skip it. The fast mode is not certification.
        raw=indexed.read_bytes()
        with ghx.Reader(indexed) as reader:
            meta=reader.manifest
            off=reader.end
            last=reader.offsets[-1]
        bad=bytearray(raw); bad[last+20]^=1
        indexed.write_bytes(bad)
        run("range",indexed,"0","0.001",ok=False)
        assert run("range",indexed,"0","0.001","--trusted-index")==encode_rows([(0,b"[0,1,0]")])
        run("range",indexed,"100","101","--trusted-index",ok=False)
        subprocess.run([str(args.api_test.resolve()),"--bad-load",str(indexed)],check=True,timeout=60)
        # Recomputed manifest SHA does not authenticate a false index.
        meta["temporal"][0]=["10000","10001","10002"]
        encoded=ghx.encode_json(meta).encode()
        indexed.write_bytes(raw[:off]+encoded+ghx.FOOTER.pack(b"GHXE",off,len(encoded),ghx.digest(encoded)))
        run("validate",indexed,ok=False)
        run("range",indexed,"0","0.001",ok=False)
        run("range",indexed,"10000","10001","--trusted-index",ok=False)
        print("revision 2 indexed ranges, sustain overlaps and trust boundary OK",flush=True)
    print("temporal cross-language conformance passed (37 exact ranges + rejection cases)",flush=True)


if __name__=="__main__":
    main()
