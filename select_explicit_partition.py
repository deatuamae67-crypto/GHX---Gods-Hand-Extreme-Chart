"""Opt-in complete-file comparison of bounded GHXO partition policies."""
import argparse
import json
import os
from pathlib import Path
import tempfile
import ghx
import explicit_ordinal_research as explicit
import ordinal_index_research as old
import explicit_partition_search as search


def build(source,destination,*,version=6,max_notes=ghx.DEFAULT_LIMIT,search_grid=False,**settings):
    """Compare two or eight verified complete candidates, retaining first on tie.

    Only the best and current complete candidates are kept on disk, in
    addition to temporary encoder work. Every candidate must match the
    baseline record digest, count and chart metadata before selection.
    """
    ghx.distinct(source,destination);dest=Path(destination)
    old.require(not dest.exists() and not dest.is_symlink(),"destination exists")
    old.require("merge_source_blocks" not in settings,"partition policy reserved")
    old.require(type(search_grid) is bool,"partition search mode")
    if search_grid:
        old.require("raw_target" not in settings and "key_limit" not in settings,"grid controls partition bounds")
        choices=search.policies(search.GRID)
    else:
        target=settings.pop("raw_target",explicit.RAW_TARGET)
        keys=settings.pop("key_limit",explicit.KEY_LIMIT)
        choices=(search.Policy(False,target,keys),search.Policy(True,target,keys))
    before=old.signature_path(source)
    with tempfile.TemporaryDirectory(prefix=".ghxo-partition-",dir=dest.parent) as tmp:
        trials=[];reference=None;best=None
        for i,policy in enumerate(choices):
            path=Path(tmp)/("candidate-%d"%i)
            report=explicit.build(source,path,version=version,max_notes=max_notes,
                                  **policy.settings(),**settings)
            old.require(old.signature_path(source)==before,"source changed")
            size=path.stat().st_size
            old.require(report["total_bytes"]==size,"candidate size")
            with explicit.View(path,max_notes) as view:
                identity=(view.record_hash.hex(),view.total,ghx.encode_json(view.reader.root_chart))
                old.require(identity[:2]==(report["record_sha256"],report["explicit_ids"]),"candidate accounting")
                if reference is None:reference=identity
                else:old.require(identity==reference,"candidate source mismatch")
            trials.append(dict(policy=policy.settings(),total_bytes=size))
            if best is None or size<best[0]:
                if best is not None:best[2].unlink()
                best=(size,i,path,report)
            else:path.unlink()
        size,i,path,report=best
        old.require(i==search.winner([t["total_bytes"] for t in trials]),"candidate rank mismatch")
        old.require(old.signature_path(source)==before,"source changed")
        os.link(path,dest)
    return dict(report,partition_policy="merged" if choices[i].merge else "legacy",
                selected_policy=i,policy_trials=trials,legacy_bytes=trials[0]["total_bytes"],
                merged_bytes=trials[1]["total_bytes"],saved_bytes=trials[0]["total_bytes"]-size)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source");p.add_argument("destination")
    p.add_argument("--version",type=int,choices=(3,4,5,6),default=6)
    p.add_argument("--max-notes",type=int,default=ghx.DEFAULT_LIMIT)
    p.add_argument("--search-grid",action="store_true",help="compare eight complete partition policies instead of two")
    a=p.parse_args()
    print(json.dumps(build(a.source,a.destination,version=a.version,max_notes=a.max_notes,
                           search_grid=a.search_grid),indent=2,sort_keys=True))


if __name__=="__main__":main()
