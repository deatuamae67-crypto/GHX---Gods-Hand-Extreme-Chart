"""Opt-in complete-file comparison of legacy and merged GHXO partitions."""
import argparse
import json
import os
from pathlib import Path
import tempfile
import ghx
import explicit_ordinal_research as explicit
import ordinal_index_research as old

def build(source,destination,*,version=6,max_notes=ghx.DEFAULT_LIMIT,**settings):
    """Compare two fully verified candidates; retain legacy policy on a tie.

    This compares only two partition policies with the same encoder settings.
    It does not claim optimal partitioning or lower compression time.
    """
    ghx.distinct(source,destination);dest=Path(destination)
    old.require(not dest.exists() and not dest.is_symlink(),"destination exists")
    old.require("merge_source_blocks" not in settings,"partition policy reserved")
    before=old.signature_path(source)
    with tempfile.TemporaryDirectory(prefix=".ghxo-partition-",dir=dest.parent) as tmp:
        candidates=[]
        for merge in (False,True):
            path=Path(tmp)/("merged" if merge else "legacy")
            report=explicit.build(source,path,version=version,max_notes=max_notes,
                                  merge_source_blocks=merge,**settings)
            old.require(old.signature_path(source)==before,"source changed")
            old.require(report["total_bytes"]==path.stat().st_size,"candidate size")
            candidates.append((report["total_bytes"],merge,path,report))
        a,b=candidates
        old.require(a[3]["record_sha256"]==b[3]["record_sha256"] and
                    a[3]["explicit_ids"]==b[3]["explicit_ids"],"candidate record mismatch")
        with explicit.View(a[2],max_notes) as left,explicit.View(b[2],max_notes) as right:
            old.require(left.record_hash==right.record_hash and left.total==right.total and
                        ghx.encode_json(left.reader.root_chart)==ghx.encode_json(right.reader.root_chart),
                        "candidate source mismatch")
        size,merge,path,report=min(candidates,key=lambda x:(x[0],x[1]))
        old.require(old.signature_path(source)==before,"source changed")
        os.link(path,dest)
    return dict(report,partition_policy="merged" if merge else "legacy",
                legacy_bytes=a[0],merged_bytes=b[0],saved_bytes=a[0]-size)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source");p.add_argument("destination")
    p.add_argument("--version",type=int,choices=(3,4,5,6),default=6)
    p.add_argument("--max-notes",type=int,default=ghx.DEFAULT_LIMIT)
    a=p.parse_args()
    print(json.dumps(build(a.source,a.destination,version=a.version,max_notes=a.max_notes),indent=2,sort_keys=True))

if __name__=="__main__":main()
