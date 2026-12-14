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


def build(source,destination,*,version=6,max_notes=ghx.DEFAULT_LIMIT,search_grid=False,compare_joint=False,**settings):
    """Compare two or eight verified complete candidates, retaining first on tie.

    With compare_joint, also try each layout with joint boundary/page
    selection. Original policies come first and retain ties.
    Only the best and current complete candidates are kept on disk, in
    addition to temporary encoder work. Every candidate must match the
    baseline record digest, count and chart metadata before selection.
    """
    ghx.distinct(source,destination);dest=Path(destination)
    old.require(not dest.exists() and not dest.is_symlink(),"destination exists")
    old.require("merge_source_blocks" not in settings,"partition policy reserved")
    old.require(type(search_grid) is bool and type(compare_joint) is bool,"partition search mode")
    old.require("joint_search" not in settings,"joint policy reserved")
    old.require(not compare_joint or (version in (5,6) and settings.get("local_stride") is None),
                "joint comparison needs v5/v6 without a fixed stride")
    if compare_joint:
        settings["local_stride"]=None
    if search_grid:
        old.require("raw_target" not in settings and "key_limit" not in settings,"grid controls partition bounds")
        choices=search.policies(search.GRID)
    else:
        target=settings.pop("raw_target",explicit.RAW_TARGET)
        keys=settings.pop("key_limit",explicit.KEY_LIMIT)
        choices=(search.Policy(False,target,keys),search.Policy(True,target,keys))
    variants=[(policy,False) for policy in choices]
    if compare_joint:
        variants.extend((policy,True) for policy in choices)
    before=old.signature_path(source)
    with tempfile.TemporaryDirectory(prefix=".ghxo-partition-",dir=dest.parent) as tmp:
        trials=[];reference=None;best=None
        for i,(policy,joint) in enumerate(variants):
            path=Path(tmp)/("candidate-%d"%i)
            options=dict(settings)
            if joint:
                options.update(local_stride=None,joint_search=True)
            report=explicit.build(source,path,version=version,max_notes=max_notes,
                                  **policy.settings(),**options)
            old.require(old.signature_path(source)==before,"source changed")
            size=path.stat().st_size
            old.require(report["total_bytes"]==size,"candidate size")
            with explicit.View(path,max_notes) as view:
                identity=(view.record_hash.hex(),view.total,ghx.encode_json(view.reader.root_chart))
                old.require(identity[:2]==(report["record_sha256"],report["explicit_ids"]),"candidate accounting")
                if reference is None:reference=identity
                else:old.require(identity==reference,"candidate source mismatch")
            trial=dict(policy=policy.settings(),total_bytes=size)
            if compare_joint:
                trial["joint_search"]=joint
            trials.append(trial)
            if best is None or size<best[0]:
                if best is not None:best[2].unlink()
                best=(size,i,path,report)
            else:path.unlink()
        size,i,path,report=best
        # Each group remains bounded to the original two or eight policies.
        width=len(choices)
        finalists=[start+search.winner([t["total_bytes"] for t in trials[start:start+width]])
                   for start in range(0,len(trials),width)]
        old.require(i==min(finalists,key=lambda k:(trials[k]["total_bytes"],k)),"candidate rank mismatch")
        old.require(old.signature_path(source)==before,"source changed")
        os.link(path,dest)
    if compare_joint:
        report.update(joint_search_selected=variants[i][1],
                      best_baseline_bytes=trials[finalists[0]]["total_bytes"])
    return dict(report,partition_policy="merged" if variants[i][0].merge else "legacy",
                selected_policy=i,policy_trials=trials,legacy_bytes=trials[0]["total_bytes"],
                merged_bytes=trials[1]["total_bytes"],saved_bytes=trials[0]["total_bytes"]-size)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source");p.add_argument("destination")
    p.add_argument("--version",type=int,choices=(3,4,5,6),default=6)
    p.add_argument("--max-notes",type=int,default=ghx.DEFAULT_LIMIT)
    p.add_argument("--search-grid",action="store_true",help="compare eight complete partition policies instead of two")
    p.add_argument("--compare-joint",action="store_true",help="also try joint boundary and page selection")
    p.add_argument("--max-page-bytes",type=int,default=explicit.adaptive_pages.MAX_PAGE_BYTES)
    a=p.parse_args()
    print(json.dumps(build(a.source,a.destination,version=a.version,max_notes=a.max_notes,
                           search_grid=a.search_grid,compare_joint=a.compare_joint,
                           max_page_bytes=a.max_page_bytes),indent=2,sort_keys=True))


if __name__=="__main__":main()
