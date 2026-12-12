"""Native global ordinal tests over actual Python-produced GHXO v1 and v2."""
import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
from time import perf_counter
import ghx
import ghx_paged as paged
import ghx_grouped as grouped
import embedded_ordinal_index_research as v1
import integrated_entropy_ordinal_research as v2
from higher_order_entropy_benchmark import debruijn

def run(binary,n):
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);src=root/"src.json";base=root/"base.ghx";group=root/"group.ghx"
        cycle=debruijn(2)
        rng=random.Random(921);ids=list(range(257))
        while len(ids)<n:
            g=(ids[-1]%4+1)%4;ids.append(g+4*rng.randrange((256-g)//4+1))
        cases=(("alternating",[b"[%d,1,0]"%(i%2) for i in range(n)]),
               ("sparse",[b"[%d,1,0]"%i for i in ids]),
               ("order2",[b"[%d,1,0]"%cycle[i%len(cycle)] for i in range(n)]),
               ("binary",[b"[1,1,0]" if i%97==0 else b"[0,1,0]" for i in range(n)]),
               ("ternary",[b"[%d,1,0]"%(i%3) for i in range(n)]),
               ("shared-prefix",[b'[123456789,1,0,"common metadata '+str(i%17).encode()+b'"]' for i in range(n)]),
               ("wide",[b"[%d,1,0]"%(i%1024) for i in range(n)]),
               ("variable",[b"[%d,1,0]"%i for i in range(n)]))
        for kind,notes in cases:
            src.write_bytes(b'{"song":{"notes":[{"sectionNotes":['+b",".join(notes)+b']}]}}')
            expected_digest=hashlib.sha256(b"".join(ghx.RECORD.pack(0,len(note))+note for note in notes)).hexdigest()
            paged.pack(src,base,"fast",8388608 if kind in ("wide","sparse","alternating") else 65536,16,False,n,False,True)
            grouped.reframe(base,group,(16,),n,True)
            rng=random.Random(921)
            ordinals=[0,n-1]+[i for i in (255,256,257,4095,4096,4097) if i<n]+[rng.randrange(n) for _ in range(300)]
            queries=(" ".join(map(str,ordinals))+"\n").encode()
            expected=b"".join(ghx.RECORD.pack(0,len(notes[i]))+notes[i] for i in ordinals)
            def call(path,query=queries,budget=n,ok=True):
                start=perf_counter()
                p=subprocess.run([str(binary),str(path),str(budget)],input=query,capture_output=True,timeout=120)
                elapsed=perf_counter()-start
                if (p.returncode==0)!=ok or p.returncode not in (0,1):
                    raise ValueError((str(path),p.returncode,p.stderr[:1000]))
                if ok:assert p.stdout==expected
                return elapsed
            for version,source in ((1,base),(1,group),(2,base)):
                dest=root/"indexed.ghx";bad=root/"bad.ghx"
                report=v1.embed(source,dest,256,n) if version==1 else v2.build(source,dest,256,256,n,True)
                assert report["record_sha256"]==expected_digest
                if version==2:
                    assert 0<=report["indexed_notes"]<=n
                    if kind in ("binary","ternary","shared-prefix","order2","wide","sparse","alternating"):assert report["indexed_notes"]==n
                    if kind=="ternary":
                        with v2.View(dest,n) as view:
                            assert all(view.reader.block_payload(i)[0] in (46,47,48,53) for i in range(view.blocks))
                    if kind=="shared-prefix":
                        with v2.View(dest,n) as view:
                            assert all(view.reader.block_payload(i)[0] in (47,48,53) for i in range(view.blocks))
                    if kind=="order2":
                        with v2.View(dest,n) as view:
                            assert all(view.reader.block_payload(i)[0] in (48,53) for i in range(view.blocks))
                    if kind=="wide":
                        with v2.View(dest,n) as view:
                            assert all(view.reader.block_payload(i)[0] in (49,50,51,52) for i in range(view.blocks))
                    if kind=="sparse":
                        with v2.View(dest,n) as view:
                            assert all(view.reader.block_payload(i)[0] in (51,52) for i in range(view.blocks))
                    if kind=="alternating":
                        with v2.View(dest,n) as view:
                            assert all(view.reader.block_payload(i)[0]==53 for i in range(view.blocks))
                elapsed=call(dest)
                call(dest,str(n).encode(),ok=False)
                call(dest,budget=n-1,ok=False)
                wire=dest.read_bytes()
                a,index_size=(v1.extent(dest) if version==1 else v2.extent(dest))
                forged=bytearray(wire)
                forged[a+96]=255
                forged[a+index_size-32:a+index_size]=hashlib.sha256(forged[a+96:a+index_size-32]).digest()
                for corrupted in (wire[:-1],wire+b"\0",bytes(forged),
                                  wire[:8]+bytes([wire[8]^1])+wire[9:]):
                    bad.write_bytes(corrupted);call(bad,ok=False)
                print(json.dumps(dict(fixture=kind,notes=n,version=version,
                    indexed_notes=report.get("indexed_notes",0),physical_bytes=len(wire),
                    queries=len(ordinals),record_sha256=expected_digest,
                    cli_verify_and_query_seconds=elapsed,verified=True)),flush=True)
                dest.unlink()
            base.unlink();group.unlink()

if __name__=="__main__":run(Path(sys.argv[1]).resolve(),int(sys.argv[2]) if len(sys.argv)>2 else 6000)
