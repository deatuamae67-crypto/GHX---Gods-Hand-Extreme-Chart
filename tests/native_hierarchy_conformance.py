"""Persistent GHXI tree: independently parse the wire format and compare exact queries."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile
from decimal import Decimal
import ghx
import ghx_paged
import ghx_hierarchy as hierarchy

FOOTER=struct.Struct("<4sQ52s32sQQQI32s")
REF=struct.Struct("<QI32s")

def independent_index(index,archive):
    data=index.read_bytes();source=archive.read_bytes()
    assert data[:8]==b"GHXI\x01\0\0\0"
    magic,size,footer,fingerprint,pages,width,offset,length,digest=FOOTER.unpack(data[-FOOTER.size:])
    assert (magic,size,footer,fingerprint)==(b"GHIE",len(source),source[-52:],hashlib.sha256(source).digest())
    with ghx_paged.PagedReader(archive) as reader:
        assert (pages,width)==(reader.page_count,reader.page_rows)
        def walk(ref,lo,hi):
            pos,n,h=ref
            payload=data[pos:pos+n]
            assert len(payload)==n and hashlib.sha256(payload).digest()==h
            p=0;tokens=[]
            for _ in range(3):
                k=struct.unpack_from("<I",payload,p)[0];p+=4
                tokens.append(Decimal(payload[p:p+k].decode("ascii")));p+=k
            bounds=tuple(tokens)
            if hi-lo==1:
                rows=reader.page(lo)
                actual=(min(x[1][0] for x in rows),max(x[1][1] for x in rows),max(x[1][2] for x in rows))
                assert bounds==actual and p==len(payload)
                return pos,bounds
            mid=(lo+hi)//2
            left=REF.unpack_from(payload,p);right=REF.unpack_from(payload,p+REF.size)
            assert p+2*REF.size==len(payload)
            a,ab=walk(left,lo,mid);b,bb=walk(right,mid,hi)
            assert left[0]+left[1]==b and right[0]+right[1]==pos
            assert bounds==(min(ab[0],bb[0]),max(ab[1],bb[1]),max(ab[2],bb[2]))
            return a,bounds
        if pages:
            assert offset+length==len(data)-FOOTER.size
            assert walk((offset,length,digest),0,pages)[0]==8
        else:assert (offset,length,digest)==(0,0,bytes(32)) and len(data)==8+FOOTER.size
    return pages

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("binary",type=Path);args=parser.parse_args()
    binary=args.binary.resolve()
    def run(*args,ok=True):
        result=subprocess.run([str(binary),*map(str,args)],capture_output=True,timeout=120)
        if (result.returncode==0)!=ok:raise AssertionError((args,result.returncode,result.stderr.decode(errors="replace")))
        return result
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);src=root/"chart.json";base=root/"chart.ghx";index=root/"chart.ghxi"
        # Deliberately duplicate notes, keep empty sections and include an
        # exact-decimal long sustain that crosses distant page boundaries.
        chart={"song":{"notes":[{"sectionNotes":[[i*100+j,j%4,0] for j in range(8)]}
                                for i in range(513)]}}
        chart["song"]["notes"][0]["sectionNotes"].extend([[0,1,100000],[0,1,100000]])
        chart["song"]["notes"][2]["sectionNotes"].append([199,2,Decimal("0.125")])
        chart["song"]["notes"].insert(10,{"marker":"unused"})
        src.write_text(ghx.encode_json(chart),encoding="utf-8")
        run("pack",src,base,"--profile","fast","--indexed","--block-size",128,"--page-rows",2,"--section-rows",16)
        original=hashlib.sha256(base.read_bytes()).digest()
        run("build-hierarchy",base,index)
        pages=independent_index(index,base);assert pages>100
        run("verify-hierarchy",base,index)
        hierarchy.verify(base,index)
        py_index=root/"python.ghxi";hierarchy.build(base,py_index)
        assert independent_index(py_index,base)==pages
        run("verify-hierarchy",base,py_index)
        again=root/"again.ghxi";run("build-hierarchy",base,again)
        assert again.read_bytes()==index.read_bytes()
        for mode in ("range","overlap"):
            for lo,hi in ((0,1),(199,"199.125"),(20000,20001),(51200,51208),(-5,90000),(9,9)):
                expected=run(mode,base,lo,hi).stdout
                actual=run("hierarchy-"+mode,base,index,lo,hi,"--trusted-index","--stats")
                assert actual.stdout==expected
                stats=json.loads(actual.stderr)
                if (lo,hi)==(20000,20001):
                    assert stats["pages"]<pages//8 and stats["nodes"]<pages//2
                    print(json.dumps({"mode":mode,"total_pages":pages,"index_bytes":index.stat().st_size,**stats}),flush=True)
        # Both language implementations consume either implementation's
        # sidecar and embedded envelope, preserving exact raw record bytes.
        embedded=root/"native-embedded.ghx";python_embedded=root/"python-embedded.ghx"
        run("embed-hierarchy",base,embedded)
        hierarchy.embed(base,python_embedded)
        for file in (embedded,python_embedded):
            a,i=hierarchy.extent(file)
            assert a==base.stat().st_size and a+i+24==file.stat().st_size
            assert file.read_bytes()[:a]==base.read_bytes()
            run("verify-embedded",file);hierarchy.verify(file)
            for mode in ("range","overlap"):
                for lo,hi in ((0,1),(199,"199.125"),(20000,20001),(9,9)):
                    expected=run(mode,base,lo,hi).stdout
                    native=run("embedded-"+mode,file,lo,hi,"--trusted-index","--stats")
                    actual=bytearray()
                    stats=hierarchy.query(file,None,str(lo),str(hi),actual.extend,
                        trusted=True,overlap=mode=="overlap")
                    assert actual==native.stdout==expected
                    assert stats==json.loads(native.stderr)
                    for sidecar in (index,py_index):
                        actual=bytearray()
                        hierarchy.query(base,sidecar,str(lo),str(hi),actual.extend,
                            trusted=True,overlap=mode=="overlap")
                        assert actual==expected
                        assert run("hierarchy-"+mode,base,sidecar,lo,hi,"--trusted-index").stdout==expected
            for kind in ("native","python"):
                extracted=root/f"extracted-{file.stem}-{kind}.ghx"
                if kind=="native":run("extract-hierarchy",file,extracted)
                else:hierarchy.extract(file,extracted)
                assert extracted.read_bytes()==base.read_bytes()
            run("embedded-range",file,0,1,ok=False)
            run("embed-hierarchy",file,root/"nested.ghx",ok=False)
            run("validate",file,ok=False)
        # Bad trailer and a flipped root byte must be rejected in both languages.
        data=bytearray(embedded.read_bytes())
        a,i=hierarchy.extent(embedded)
        for pos in (len(data)-1,a+FOOTER.unpack(data[a+i-FOOTER.size:a+i])[-3]):
            bad=root/"bad-embedded.ghx";changed=bytearray(data);changed[pos]^=1;bad.write_bytes(changed)
            run("verify-embedded",bad,ok=False)
            try:hierarchy.verify(bad)
            except ValueError:pass
            else:raise AssertionError("corrupt embedded file accepted")
        run("hierarchy-range",base,index,0,1,ok=False)
        run("hierarchy-range",base,index,2,1,"--trusted-index",ok=False)
        run("build-hierarchy",base,index,ok=False)
        assert hashlib.sha256(base.read_bytes()).digest()==original
        bad=root/"bad.ghxi";data=bytearray(index.read_bytes())
        # Root hash mismatch is rejected even in the trusted selective path.
        offset=FOOTER.unpack(data[-FOOTER.size:])[-3]
        data[offset]^=1;bad.write_bytes(data)
        run("hierarchy-range",base,bad,0,1,"--trusted-index",ok=False)
        run("verify-hierarchy",base,bad,ok=False)
        # Truncation and mismatched archive binding.
        bad.write_bytes(index.read_bytes()[:-1]);run("verify-hierarchy",base,bad,ok=False)
        src.write_text('{"song":{"notes":[{"sectionNotes":[[1,0,0]]}]}}')
        other=root/"other.ghx";run("pack",src,other,"--indexed","--page-rows",2)
        run("hierarchy-range",other,index,0,1,"--trusted-index",ok=False)
        refused=root/"refused.ghxi";run("build-hierarchy",base,refused,"--max-notes",1,ok=False)
        assert not refused.exists()
        plain=root/"plain.ghx";run("pack",src,plain,"--page-rows",2)
        run("build-hierarchy",plain,refused,ok=False);assert not refused.exists()
        src.write_text('{"song":{"notes":[]}}')
        empty=root/"empty.ghx";ei=root/"empty.ghxi"
        run("pack",src,empty,"--indexed","--section-rows",1)
        run("build-hierarchy",empty,ei);assert independent_index(ei,empty)==0
        assert run("hierarchy-range",empty,ei,0,1,"--trusted-index").stdout==b""
        for name in ("native","python"):
            combined=root/f"empty-{name}.ghx"
            if name=="native":run("embed-hierarchy",empty,combined)
            else:hierarchy.embed(empty,combined)
            run("verify-embedded",combined);hierarchy.verify(combined)
            assert run("embedded-range",combined,0,1,"--trusted-index").stdout==b""
        print("Persistent hierarchy and embedded GHXH: exact cross-language queries, pruning, corruption and rollback OK",flush=True)
if __name__=="__main__":main()
