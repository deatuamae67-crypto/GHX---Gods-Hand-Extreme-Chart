"""Assemble a deterministic native ZIP from a CMake installation.

Windows UCRT64 dependencies are collected recursively via objdump.
Linux records system dependencies rather than redistributing system libraries.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
import tempfile
import zipfile

def digest(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1<<20),b""):h.update(chunk)
    return h.hexdigest()

def run(*args):
    return subprocess.run(list(map(str,args)),check=True,capture_output=True,text=True,errors="replace").stdout

def windows_dependencies(binary,directory,objdump):
    prefix={p.name.casefold():p for p in directory.iterdir() if p.is_file()}
    system=Path(os.environ["SystemRoot"])/"System32"
    pending=[binary];seen=set();copied={}
    while pending:
        path=pending.pop()
        if path.name.casefold() in seen:continue
        seen.add(path.name.casefold())
        imports=re.findall(r"DLL Name:\s*([^\r\n]+)",run(objdump,"-p",path))
        for name in imports:
            name=name.strip()
            if Path(name).name!=name:raise ValueError("invalid imported DLL name")
            key=name.casefold()
            if key in seen:continue
            if key in prefix:
                src=prefix[key];dst=binary.parent/src.name
                if not dst.exists():shutil.copyfile(src,dst)
                copied[src.name]=digest(dst);pending.append(dst)
            elif key.startswith(("api-ms-win-","ext-ms-win-")) or (system/name).is_file():
                continue
            else:raise FileNotFoundError("unresolved runtime DLL: "+name)
    return copied

def assemble(stage,output,metadata,dll_dir=None,objdump=None):
    if output.exists():raise FileExistsError(output)
    with tempfile.TemporaryDirectory(prefix="ghx-package-") as tmp:
        root=Path(tmp)/"ghx";shutil.copytree(stage,root)
        binary=root/"bin"/("ghx-native.exe" if os.name=="nt" else "ghx-native")
        if not binary.is_file():raise FileNotFoundError(binary)
        if os.name=="nt":
            if dll_dir is None or objdump is None:raise ValueError("Windows dependency paths required")
            dependencies=windows_dependencies(binary,dll_dir,objdump)
        else:
            # ldd includes ASLR-dependent load addresses; normalize only those.
            dependencies=re.sub(r"\s+\(0x[0-9a-fA-F]+\)", "", run("ldd",binary))
            if "not found" in dependencies:raise RuntimeError("unresolved Linux runtime dependency")
        info=dict(metadata,platform=platform.platform(),architecture=platform.machine(),
                  runtime_dependencies=dependencies,
                  dependency_policy="bundled non-system DLLs" if os.name=="nt" else "system shared libraries required")
        (root/"BUILD.json").write_text(json.dumps(info,indent=2,sort_keys=True)+"\n",encoding="utf-8")
        paths=sorted(p for p in root.rglob("*") if p.is_file())
        manifest="".join(f"{digest(p)}  {p.relative_to(root).as_posix()}\n" for p in paths)
        (root/"SHA256SUMS").write_text(manifest,encoding="utf-8",newline="\n")
        output.parent.mkdir(parents=True,exist_ok=True)
        with zipfile.ZipFile(output,"x",compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
            for p in sorted(q for q in root.rglob("*") if q.is_file()):
                rel=p.relative_to(root).as_posix()
                entry=zipfile.ZipInfo(rel,(1980,1,1,0,0,0));entry.create_system=3
                mode=0o755 if rel.startswith("bin/") else 0o644
                entry.external_attr=(stat.S_IFREG|mode)<<16
                entry.compress_type=zipfile.ZIP_DEFLATED
                # Stream binaries and DLLs rather than retaining them in memory.
                with p.open("rb") as src,z.open(entry,"w") as dst:shutil.copyfileobj(src,dst,1<<20)
        checksum=digest(output)
        output.with_suffix(output.suffix+".sha256").write_text(f"{checksum}  {output.name}\n",encoding="utf-8")
        return checksum

def verify_extract(bundle,dest):
    """Check all manifest paths and digests before running installed binaries."""
    dest.mkdir(parents=True,exist_ok=False)
    with zipfile.ZipFile(bundle) as z:
        names=z.namelist()
        if len(set(names))!=len(names) or any(Path(n).is_absolute() or ".." in Path(n).parts or "\\" in n or ":" in n for n in names):
            raise ValueError("invalid package paths")
        z.extractall(dest)
    manifest={}
    for line in (dest/"SHA256SUMS").read_text(encoding="utf-8").splitlines():
        checksum,name=line.split("  ",1)
        if name in manifest or name not in names or not re.fullmatch("[0-9a-f]{64}",checksum):
            raise ValueError("invalid package manifest")
        manifest[name]=checksum
    if set(manifest)!=set(names)-{"SHA256SUMS"}:raise ValueError("incomplete package manifest")
    for name,checksum in manifest.items():
        path=dest/name
        if digest(path)!=checksum:raise ValueError("package digest mismatch: "+name)
        if os.name!="nt" and name.startswith("bin/"):path.chmod(0o755)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("stage",type=Path);p.add_argument("output",type=Path)
    p.add_argument("--commit",required=True);p.add_argument("--dll-dir",type=Path);p.add_argument("--objdump",type=Path)
    p.add_argument("--inventory",type=Path);a=p.parse_args()
    metadata={"commit":a.commit}
    if a.inventory:metadata["build_inventory"]=a.inventory.read_text(encoding="utf-8",errors="replace")
    first=assemble(a.stage,a.output,metadata,a.dll_dir,a.objdump)
    # This tests assembly determinism from identical installed inputs.
    with tempfile.TemporaryDirectory() as tmp:
        other=Path(tmp)/a.output.name
        if assemble(a.stage,other,metadata,a.dll_dir,a.objdump)!=first:
            raise ValueError("nondeterministic package assembly")
    print(json.dumps({"archive":str(a.output),"sha256":first,"deterministic_assembly":True}))
if __name__=="__main__":main()
