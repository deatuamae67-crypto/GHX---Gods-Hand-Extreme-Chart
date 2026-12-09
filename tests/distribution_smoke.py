"""Test the installed wheel and extracted native bundle outside the checkout."""
import argparse
from importlib.metadata import version
import json
import os
from pathlib import Path
import subprocess
import sys
import sysconfig
import tempfile
import ghx
import ghx_tool

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--native",type=Path,required=True)
    p.add_argument("--checkout",type=Path,required=True);a=p.parse_args()
    checkout=a.checkout.resolve();binary=a.native.resolve()
    assert not Path(ghx.__file__).resolve().is_relative_to(checkout),ghx.__file__
    assert version("ghx-chart")==ghx_tool.VERSION=="0.45.0"
    scripts=Path(sysconfig.get_path("scripts"))
    env=dict(os.environ);env.pop("PYTHONPATH",None)
    env["PATH"]=str(Path(os.environ["SystemRoot"])/"System32")+os.pathsep+os.environ["SystemRoot"] if os.name=="nt" else "/usr/bin:/bin"
    with tempfile.TemporaryDirectory(prefix="ghx-installed-smoke-") as tmp:
        root=Path(tmp)
        def run(exe,*args,ok=True):
            result=subprocess.run([str(exe),*map(str,args)],cwd=root,env=env,capture_output=True,timeout=120)
            if (result.returncode==0)!=ok:
                raise AssertionError((exe,args,result.returncode,result.stderr[-2000:]))
            return result.stdout
        def cli(name,*args,ok=True):
            return run(scripts/(name+(".exe" if os.name=="nt" else "")),*args,ok=ok)
        for name in ("ghx-tool","ghx","ghx-paged","ghx-grouped","ghx-train","ghx-hierarchy","ghx-edit","ghx-thr","ghx-corpus-audit"):
            cli(name,"--help")
        assert cli("ghx-tool","--version").strip()==run(binary,"--version").strip()==b"GHX 0.45.0"
        run(binary,"--help")
        source=root/"original.json"
        source.write_text('{"song":{"custom":"é","notes":[{"sectionNotes":[[1,0,0],[1,0,0],[-0.000,2,1E-20]],"bpm":120},{"marker":"empty"},{"sectionNotes":[[2,1,1]]}]}}',encoding="utf-8")
        paths={}
        for rev in (1,2):
            dest=root/f"rev-{rev}.ghx";args=["--indexed"] if rev==2 else []
            cli("ghx","pack",source,dest,"--profile","fast",*args);paths[rev]=dest
        for rev in (3,4,6):
            dest=root/f"rev-{rev}.ghx";args=["--compact-blocks"] if rev>=4 else []
            if rev==6:args+=["--section-rows","1"]
            cli("ghx-paged","pack",source,dest,"--profile","fast","--page-rows","1",*args);paths[rev]=dest
            if rev in (4,6):
                target=root/f"rev-{rev+1}.ghx";cli("ghx-train",dest,target,"--force");paths[rev+1]=target
        grouped=root/"rev-8.ghx";cli("ghx-grouped",paths[7],grouped,"--widths","16","--force");paths[8]=grouped
        expected=ghx.decode_json(source.read_bytes());raw=run(binary,"records",paths[1])
        for rev,path in sorted(paths.items()):
            report=json.loads(cli("ghx-tool","validate",path))
            assert report["revision"]==rev and report["actual_notes"]==4
            assert run(binary,"records",path)==raw
            output=root/f"restored-{rev}.json"
            cli("ghx-tool","unpack",path,output)
            assert ghx.decode_json(output.read_bytes())==expected
            before=output.read_bytes();cli("ghx-tool","unpack",path,output,ok=False)
            assert output.read_bytes()==before
            refused=root/"refused.json";cli("ghx-tool","unpack",path,refused,"--max-notes",3,ok=False);assert not refused.exists()
        envelope=root/"embedded.ghx";cli("ghx-hierarchy","embed",grouped,envelope)
        assert json.loads(cli("ghx-tool","validate",envelope,"--embedded"))["actual_notes"]==4
        output=root/"embedded.json";cli("ghx-tool","unpack",envelope,output,"--embedded")
        assert ghx.decode_json(output.read_bytes())==expected
        run(binary,"verify-embedded",envelope)
        print(json.dumps({"installed_wheel":True,"native_bundle":True,"revisions":list(range(1,9)),
                          "embedded":True,"cli_commands":9,"verified":True}),flush=True)
if __name__=="__main__":main()
