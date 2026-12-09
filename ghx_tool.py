"""Unified installed CLI for ordinary GHX revisions 1–8 and GHXH envelopes."""
import argparse
import json
import os
from pathlib import Path
import tempfile
import zlib
import lzma
import ghx
import ghx_paged as paged
import ghx_hierarchy as hierarchy
import train_models
import validate_ghx
import validate_paged

VERSION="0.45.0"

def revision(path):
    with open(path,"rb") as f:magic,rev=ghx.HEADER.unpack(ghx.exact_read(f,8))
    if magic!=b"GHX1" or not 1<=rev<=8:ghx.fail("unsupported GHX header")
    return rev

def validate(path,limit=ghx.DEFAULT_LIMIT,embedded=False):
    rev=revision(path)
    if embedded:result=hierarchy.verify(path,max_notes=limit)
    else:result=(validate_paged.validate if rev>=3 else validate_ghx.validate)(path,limit)
    return dict(result,revision=rev,embedded=embedded)

def unpack(source,destination,limit=ghx.DEFAULT_LIMIT,embedded=False):
    """Streaming JSON output, including section-paged metadata; no overwrite."""
    source=Path(source);dest=Path(destination);ghx.distinct(source,dest)
    if dest.exists() or dest.is_symlink():ghx.fail("destination exists")
    initial=train_models.fingerprint(source)
    report=validate(source,limit,embedded)
    rev=report["revision"]
    cls=paged.PagedReader if rev>=3 else ghx.Reader
    kwargs={"logical_size":hierarchy.extent(source)[0]} if embedded else {}
    with tempfile.TemporaryDirectory(prefix=".ghx-export-",dir=dest.parent) as tmp:
        target=Path(tmp)/"chart.json"
        with cls(source,**kwargs) as reader,target.open("w",encoding="utf-8",newline="\n") as out:
            chart=reader.root_chart if rev>=3 else reader.chart
            skeletons=reader.sections if rev>=3 else ghx.sections_of(chart)
            records=reader.records(limit);current=next(records,None);total=0
            def obj(value,special):
                out.write("{")
                for i,(key,val) in enumerate(value.items()):
                    if i:out.write(",")
                    out.write(ghx.encode_json(key)+":")
                    if key in special:special[key](val)
                    else:out.write(ghx.encode_json(val))
                out.write("}")
            def sections(_):
                nonlocal current,total
                out.write("[")
                for i,section in enumerate(skeletons):
                    if i:out.write(",")
                    def notes(_):
                        nonlocal current,total
                        out.write("[");first=True
                        while current is not None and current[0]==i:
                            if not first:out.write(",")
                            out.write(ghx.encode_json(current[1]))
                            total+=1;first=False;current=next(records,None)
                        out.write("]")
                    obj(section,{"sectionNotes":notes})
                out.write("]")
            obj(chart,{"song":lambda value:obj(value,{"notes":sections})})
            if current is not None or total!=report["actual_notes"]:ghx.fail("unconsumed notes")
            out.write("\n");out.flush();os.fsync(out.fileno())
        if train_models.fingerprint(source)!=initial:ghx.fail("source changed during export")
        os.link(target,dest)
    return {"actual_notes":total,"revision":rev,"embedded":embedded,"valid":True}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version",action="version",version="GHX "+VERSION)
    sub=parser.add_subparsers(dest="command",required=True)
    for name in ("validate","unpack"):
        p=sub.add_parser(name);p.add_argument("source")
        if name=="unpack":p.add_argument("destination")
        p.add_argument("--max-notes",type=int,default=ghx.DEFAULT_LIMIT)
        p.add_argument("--embedded",action="store_true",help="verify the GHXH envelope and its archive prefix")
    a=parser.parse_args()
    try:
        if a.command=="validate":result=validate(a.source,a.max_notes,a.embedded)
        else:result=unpack(a.source,a.destination,a.max_notes,a.embedded)
        print(json.dumps(result));return 0
    except (ValueError,OSError,EOFError,zlib.error,lzma.LZMAError,RecursionError) as e:
        parser.exit(1,"GHX: "+str(e)+"\n")

if __name__=="__main__":raise SystemExit(main())
