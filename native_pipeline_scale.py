"""Native pipeline scale and real process termination test; Python drives and verifies."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import tempfile
import time
import ghx
import psutil
import validate_paged

def require(ok,msg):
    if not ok:raise ValueError(msg)

def footprint(root):
    total=0
    for p in root.rglob("*"):
        try:
            if p.is_file():total+=p.stat().st_size
        except FileNotFoundError:pass
    return total

def fixture(path,n,pattern):
    h=hashlib.sha256()
    with path.open("wb") as f:
        f.write(b'{"song":{"name":"native-scale","notes":[')
        for begin in range(0,n,4096):
            section=begin//4096
            if begin:f.write(b",")
            f.write(b'{"lengthInSteps":16,"sectionNotes":[')
            buf=bytearray()
            for i in range(begin,min(n,begin+4096)):
                if pattern=="identical":note=b"[0,1,0]"
                elif pattern=="stacks":note=("[%d,%d,0]"%(i//32*7,(i//8)%4)).encode()
                elif i%4==0:note=('[%d,%d,%d,"%08x"]'%(i//4*7,(i//2)%4,(i//4)%17,(i*2654435761)&0xffffffff)).encode()
                else:note=("[%d,%d,0]"%(i//4*7,(i//2)%4)).encode()
                if i!=begin:buf.extend(b",")
                buf.extend(note);h.update(ghx.RECORD.pack(section,len(note)));h.update(note)
            f.write(buf);f.write(b"]}")
        f.write(b"]}}")
    return h.hexdigest()

def progress(work,kind):
    try:
        if kind=="stage":
            raw=(work/"state.bin").read_bytes()
            if len(raw)!=169 or raw[:8]!=b"GXSJ\x01\0\0\0" or hashlib.sha256(raw[:137]).digest()!=raw[137:]:return None
            return dict(notes=struct.unpack_from("<Q",raw,64)[0],chunks=struct.unpack_from("<Q",raw,96)[0])
        d=json.loads((work/"state.json").read_bytes())
        return dict(notes=d["notes"],chunks=d["chunk"])
    except (OSError,ValueError,KeyError,struct.error):return None

def run(binary,n,pattern,profile,workdir,report_path,workers,chunk,block,crash):
    with tempfile.TemporaryDirectory(prefix="ghx-native-scale-",dir=workdir) as tmp:
        root=Path(tmp);src=root/"chart.json";stage=root/"chart.stage";index=root/"chart.gxsi"
        direct=root/"direct.ghx";dest=root/"resumed.ghx";sw=root/"stage-work";work=root/"pack-work"
        temp=root/"tmp";temp.mkdir()
        require(shutil.disk_usage(root).free>=n*160+(256<<20),"insufficient estimated free disk for benchmark")
        phases=[]
        def emit(d):
            phases.append(d);print(json.dumps(d,sort_keys=True),flush=True)
        def native(label,*args,interrupt=None):
            stdout=root/"stdout.tmp";stderr=root/"stderr.tmp"
            env=dict(os.environ,TMPDIR=str(temp),TMP=str(temp),TEMP=str(temp))
            start=time.perf_counter();rss=disk=0;observed=None;killed=False;next_disk=0
            with stdout.open("wb") as out,stderr.open("wb") as err:
                p=subprocess.Popen([str(binary),*map(str,args)],stdout=out,stderr=err,env=env)
                try:
                    try:proc=psutil.Process(p.pid)
                    except psutil.NoSuchProcess:proc=None
                    while p.poll() is None:
                        if proc:
                            try:
                                info=proc.memory_info();rss=max(rss,info.rss,getattr(info,"peak_wset",0))
                            except (psutil.NoSuchProcess,psutil.AccessDenied):pass
                        now=time.perf_counter()
                        if now>=next_disk:disk=max(disk,footprint(root));next_disk=now+.2
                        if interrupt:
                            state=progress(*interrupt)
                            if state and n//3<=state["notes"]<n and state["chunks"]>0:
                                observed=state
                                if p.poll() is None:p.kill();killed=True
                                break
                        time.sleep(.01)
                    code=p.wait()
                finally:
                    if p.poll() is None:p.kill();p.wait()
            metrics=dict(phase=label,seconds=time.perf_counter()-start,exit_code=code,
                         sampled_peak_native_rss_bytes=rss,sampled_peak_workspace_logical_bytes=max(disk,footprint(root)))
            if interrupt:
                require(killed and code!=0,"live partial process termination not demonstrated")
                w,kind=interrupt;committed=progress(w,kind)
                require(committed and observed and observed["notes"]<=committed["notes"]<n,"no partial committed checkpoint after kill")
                # Only remove stale objects belonging to this reaped child.
                lock=w/"lock"
                if lock.exists():lock.rmdir()
                next_state=w/("state.next.bin" if kind=="stage" else "state.native-next.json")
                if next_state.exists():next_state.unlink()
                emit(dict(metrics,killed=True,committed=committed));return committed
            require(code==0,label+" failed: "+stderr.read_text(errors="replace")[-1500:])
            result=json.loads(stdout.read_text());emit(dict(metrics,result=result));return result
        start=time.perf_counter();expected=fixture(src,n,pattern)
        emit(dict(phase="fixture",seconds=time.perf_counter()-start,source_bytes=src.stat().st_size,record_sha256=expected))
        common=["--profile",profile,"--block-size",block,"--page-rows",128,"--section-rows",128,"--adaptive-blocks","--max-notes",n]
        native("direct_pack","pack",src,direct,*common,"--compact-blocks","--indexed","--workers",workers)
        def verify(label,path):
            start=time.perf_counter();v=validate_paged.validate(path,n)
            require(v["actual_notes"]==n and v["record_sha256"]==expected,label+" digest mismatch")
            emit(dict(phase=label,seconds=time.perf_counter()-start,bytes=path.stat().st_size,record_sha256=expected))
        verify("direct_independent_verify",direct)
        stage_args=["stage-build",src,stage,index,"--target-bytes",chunk,"--max-notes",n,"--checkpoint",sw]
        if crash:
            killed=native("stage_killed",*stage_args,interrupt=(sw,"stage"))
            result=native("stage_resume",*stage_args)
            require(result["recovered_notes"]==killed["notes"] and result["recovered_chunks"]==killed["chunks"],"stage resume boundary mismatch")
        else:result=native("stage_build",*stage_args)
        require(result["actual_notes"]==n and result["record_sha256"]==expected,"stage digest mismatch")
        native("checkpoint_init","checkpoint-init",src,stage,index,work,*common,"--persist-pages")
        args=["checkpoint-advance",src,stage,index,work,"--workers",workers]
        if crash:
            killed=native("pack_killed",*args,interrupt=(work,"pack"))
            result=native("pack_resume",*args)
            require(result["recovered_chunks"]==killed["chunks"],"pack resume boundary mismatch")
        else:result=native("pack_advance",*args)
        require(result["complete"] and result["actual_notes"]==n,"incomplete checkpoint")
        final=native("finalize","checkpoint-finalize",src,stage,index,work,dest)
        require(final["actual_notes"]==n and final["record_sha256"]==expected,"final digest mismatch")
        verify("final_independent_verify",dest)
        report=dict(schema=1,notes=n,pattern=pattern,profile=profile,workers=workers,chunk_target=chunk,block_target=block,
                    platform=platform.platform(),crash_test=crash,source_bytes=src.stat().st_size,stage_bytes=stage.stat().st_size,
                    index_bytes=index.stat().st_size,direct_bytes=direct.stat().st_size,resumed_bytes=dest.stat().st_size,
                    direct_bytes_per_note=direct.stat().st_size/n,resumed_bytes_per_note=dest.stat().st_size/n,
                    workspace_bytes=footprint(work),stage_workspace_bytes=footprint(sw),record_sha256=expected,verified=True,
                    sampled_peak_native_rss_bytes=max(x.get("sampled_peak_native_rss_bytes",0) for x in phases),
                    sampled_peak_workspace_logical_bytes=max(x.get("sampled_peak_workspace_logical_bytes",0) for x in phases),
                    measurement_scope="sampled native child RSS; logical file lengths under benchmark root, excludes unlinked/external temporary files and Python memory",
                    phases=phases)
        report_path.parent.mkdir(parents=True,exist_ok=True)
        report_path.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n",encoding="utf-8")
        print(json.dumps({k:v for k,v in report.items() if k!="phases"},sort_keys=True),flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--native",required=True,type=Path)
    p.add_argument("--notes",type=int,default=1000000);p.add_argument("--pattern",choices=("mixed","stacks","identical"),default="mixed")
    p.add_argument("--profile",choices=("fast","balanced","absolute"),default="fast");p.add_argument("--workers",type=int,choices=(1,2,3,4),default=4)
    p.add_argument("--chunk-target",type=int,choices=(65536,1048576,8388608),default=1048576);p.add_argument("--block-target",type=int,default=1<<20)
    p.add_argument("--workdir",type=Path);p.add_argument("--report",required=True,type=Path);p.add_argument("--no-crash",action="store_true");a=p.parse_args()
    require(1<=a.notes<=2**32*4096 and 1<=a.block_target<=ghx.MAX_BLOCK,"invalid benchmark limits")
    run(a.native.resolve(),a.notes,a.pattern,a.profile,a.workdir,a.report.resolve(),a.workers,a.chunk_target,a.block_target,not a.no_crash)
if __name__=="__main__":main()
