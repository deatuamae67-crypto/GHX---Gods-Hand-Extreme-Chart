"""Cross-language revision 8 actual file conversion and selective queries."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile
import ghx_paged as paged
import ghx_grouped as grouped
import validate_paged
from test_grouped import make_bases,verify_pair,fixture

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("binary",type=Path)
    a=parser.parse_args();binary=a.binary.resolve()
    def run(*args,ok=True):
        p=subprocess.run([str(binary),*map(str,args)],capture_output=True,timeout=180)
        if (p.returncode==0)!=ok:raise AssertionError((args,p.returncode,p.stderr.decode(errors="replace")))
        return p.stdout
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);n=600
        for source in make_bases(root,n):
            expected=run("records",source)
            for width in (16,64,256):
                py=root/f"{source.stem}-{width}-py.ghx";native=root/f"{source.stem}-{width}-native.ghx"
                grouped.reframe(source,py,(width,),n,True)
                info=json.loads(run("reframe-groups",source,native,"--widths",width,"--force","--max-notes",n))
                assert info["bytes"]==native.stat().st_size and info["group_width"]==width
                for target in (py,native):
                    verify_pair(source,target,width,n)
                    assert run("records",target)==expected
                    assert json.loads(run("validate",target))["actual_notes"]==n
                    assert json.loads(run("inspect",target))["revision"]==8
                    with paged.PagedReader(target) as r:
                        block=r.block_count//2;directory=r.directory;table=r.grouped.table
                    assert run("block",target,block)==run("block",source,block)
                    assert run("range",target,0,100)==run("range",source,0,100)
                    bad=root/"bad.ghx";data=bytearray(target.read_bytes());data[directory+table]^=1;bad.write_bytes(data)
                    run("validate",bad,ok=False)
                back=root/f"{source.stem}-{width}-back.ghx"
                run("reframe-groups",py,back,"--widths",0,"--force")
                verify_pair(source,back,0,n)
            best=root/f"{source.stem}-best.ghx"
            report=json.loads(run("reframe-groups",source,best))
            assert report["bytes"]==min([source.stat().st_size]+[c["bytes"] for c in report["candidates"]])
            assert run("records",best)==expected
        src=root/"small.json";fixture(src,300);winner=root/"winner.ghx"
        report=json.loads(run("pack",src,winner,"--profile","fast","--page-rows",1,"--block-size",128,
                              "--indexed","--group-targets",16,64,"--section-targets",1,"--train-models"))
        assert report["candidates"]==13
        assert validate_paged.validate(winner,300)["actual_notes"]==300
        print("revision 8 cross-language, full-file search, range and corruption OK",flush=True)
if __name__=="__main__":main()
