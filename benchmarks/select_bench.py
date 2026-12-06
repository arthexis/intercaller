"""Compare stock and experimental binary SELECT via isolated static linking."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import tempfile
import shutil

from ick_source import source
from run import ROOT, compile_command, run
from steady import oracle

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ick", default="ick")
    p.add_argument("--cc", default="gcc")
    p.add_argument("--include",default=os.environ.get("ICKINCLUDEDIR"))
    p.add_argument("--lib",default=os.environ.get("ICKLIBDIR"))
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--repeats",type=int,default=3)
    p.add_argument("--smoke",action="store_true")
    args = p.parse_args()
    if not args.include or not args.lib or not 1 <= args.repeats <= 9:
        p.error("provide include/lib and 1..9 repeats")
    ick,cc = (str(Path(shutil.which(x) or x).resolve()) for x in (args.ick,args.cc))
    n=20 if args.smoke else 20000
    count=n*25
    with tempfile.TemporaryDirectory(prefix="intercaller-select-") as tmp:
        d=Path(tmp)
        measure=d/"measure"
        compile_command([cc,"-O2",str(ROOT/"benchmarks/measure.c"),"-o",str(measure)],d)
        test=d/"selftest"
        compile_command([cc,"-O2","-DSELECT_SELFTEST",str(ROOT/"benchmarks/select_probe.c"),"-o",str(test)],d)
        checked=subprocess.check_output([str(test)],text=True,timeout=30).strip()
        path=d/"alias.i"
        path.write_text(source("alias",n,batches=25))
        compile_command([ick,"-b","-Of","-c",path.name],d)
        commands={}
        base=[cc,"-O2","-I"+args.include,"-L"+args.lib,str(path.with_suffix(".c"))]
        for mode in ("stock","candidate"):
            exe=d/mode
            flags=[] if mode=="stock" else [str(ROOT/"benchmarks/select_probe.c"),"-Wl,--wrap=ick_iselect"]
            compile_command([*base,*flags,"-o",str(exe),"-lick"],d)
            commands[mode]=[str(exe),"+wimpmode"]
        rows={mode:[] for mode in commands}
        for i in range(args.repeats):
            names=list(commands)
            if i%2: names.reverse()
            for mode in names:
                out,sample=run(commands[mode],d,30,measure)
                if out!=oracle("alias",count):
                    raise RuntimeError(f"{mode} output mismatch")
                rows[mode].append(sample)
        result={"revision":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
                "ick_sha256":hashlib.sha256(Path(ick).read_bytes()).hexdigest(),
                "platform":os.uname().machine,"load_average":os.getloadavg(),
                "iterations":count,"checks":checked,
                "results":{m:{"samples":s,"median_wall_ns":statistics.median(x["wall_ns"] for x in s)} for m,s in rows.items()}}
        args.output.write_text(json.dumps(result,indent=2)+"\n")
        print(json.dumps(result,indent=2))

if __name__=="__main__":
    main()
