"""Build a private C-INTERCAL 0.30 compiler from release-generated sources.

Uses the matching stock package's configured headers and runtime. No install,
no parser regeneration, no modification of the supplied source tree.
"""
import argparse
import hashlib
import os
import sys
from pathlib import Path
import shutil
import subprocess

HERE=Path(__file__).resolve().parent
SOURCE_FILES=("feh2.c","dekludge.c","ick_lose.c","fiddle.c","perpet.c","uncommon.c")

def checked(cmd, cwd, timeout=120, **kwargs):
    subprocess.run(cmd,cwd=cwd,check=True,timeout=timeout,**kwargs)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",type=Path,required=True)
    p.add_argument("--include",type=Path,required=True)
    p.add_argument("--build-dir",type=Path,required=True)
    p.add_argument("--cc",default="gcc")
    p.add_argument("--keep", action="store_true")
    p.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    a=p.parse_args()
    if not a.worker:
        supervisor = HERE.parents[1] / "ci/workspace.py"
        keep = ["--keep"] if a.keep else []
        os.execv(sys.executable, [sys.executable, str(supervisor), *keep,
                 "--output", str(a.build_dir), "--", sys.executable,
                 str(Path(__file__).resolve()), "--worker", *sys.argv[1:]])
    up=a.source.resolve()
    d=Path(os.environ["RUNNER_TEMP"])/"compiler"
    d.mkdir(parents=True,exist_ok=False)
    # A new directory is mandatory; the only patched files are in this copy.
    for name in ("src","buildaux","prebuilt"):
        shutil.copytree(up/name,d/name)
    for f in ("parser.c","parser.h","lexer.c","oil-oil.c"):
        shutil.copyfile(d/"prebuilt"/f,d/f)
    shutil.copyfile(a.include/"config.h",d/"config.h")
    checked(["patch","--batch","--fuzz=0","-p1","-i",str(HERE/"compiler-native.patch")],d)
    checked(["patch","--batch","--fuzz=0","-p1","-i",str(HERE/"compiler-expanded.patch")],d)
    cc=shutil.which(a.cc)
    if not cc: raise ValueError("C compiler missing")
    common=[cc,"-O2","-fcommon","-I.","-Isrc","-DICK_HAVE_STDINT_H=1","-DYYDEBUG"]
    checked([*common,"oil-oil.c","-o","oil"],d)
    with (d/"src/idiotism.oil").open("rb") as stream:
        checked([str(d/"oil")],d,stdin=stream)
    oils=sorted(p.name for p in d.glob("oilout*.c"))
    if not oils: raise RuntimeError("optimizer generation failed")
    checked([*common,"-c",*oils],d)
    checked([*common,*("src/"+x for x in SOURCE_FILES),"parser.c","lexer.c",
             *(Path(x).with_suffix(".o").name for x in oils),"-o","ick-native"],d)
    shutil.move(d/"ick-native", Path(os.environ["INTERCALLER_RESULT"])/"ick-native")
    print(a.build_dir/"ick-native",hashlib.sha256((Path(os.environ["INTERCALLER_RESULT"])/"ick-native").read_bytes()).hexdigest())

if __name__=="__main__":
    main()
