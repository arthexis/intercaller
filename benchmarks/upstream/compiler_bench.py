"""Compare stock and -N compiler outputs at 500k iterations."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import statistics
import sys
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ick_source import source
from run import ROOT,compile_command,run
from steady import oracle
from run import expected as standard_expected

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ick",type=Path,required=True)
    p.add_argument("--include",required=True)
    p.add_argument("--lib",required=True)
    p.add_argument("--syslib",type=Path,required=True)
    p.add_argument("--case",choices=("arithmetic","stash","sieve"),default="arithmetic")
    p.add_argument("--smoke",action="store_true")
    p.add_argument("--repeats",type=int,default=3)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    if not 1<=a.repeats<=9: p.error("repeats must be 1..9")
    ick=str(a.ick.resolve())
    os.environ["ICKSYSDIR"]=str(a.syslib.resolve().parent)
    n=20 if a.smoke else 20000
    count=(256 if a.smoke else 65536) if a.case=="sieve" else n*25
    expected=standard_expected("sieve",count) if a.case=="sieve" else oracle(a.case,count)
    report={"compiler_sha256":hashlib.sha256(Path(ick).read_bytes()).hexdigest(),
            "syslib_sha256":hashlib.sha256(a.syslib.read_bytes()).hexdigest(),
            "case":a.case,"iterations":count,"platform":os.uname().machine,
            "load_average":os.getloadavg(),"results":[]}
    with tempfile.TemporaryDirectory(prefix="ick-compiler-bench-") as tmp:
        d=Path(tmp);measure=d/"measure";baseline=d/"baseline"
        compile_command(["gcc","-O2",str(ROOT/"benchmarks/measure.c"),"-o",str(measure)],d)
        compile_command(["gcc","-O2",str(ROOT/"benchmarks/baseline.c"),"-o",str(baseline)],d)
        commands={"c":[str(baseline),a.case,str(count)],
                  "cpython":[sys.executable,str(ROOT/"benchmarks/baseline.py"),a.case,str(count)]}
        for mode,flags in (("stock",[]),("native",["-N"])):
            path=d/(mode+".i");path.write_text(source("sieve",count) if a.case=="sieve" else source(a.case,n,batches=25))
            compile_command([ick,"-b","-Of",*flags,"-c",path.name],d)
            c=path.with_suffix(".c")
            sites=c.read_text().count("/* guarded native syslib ")
            if bool(sites)!=(mode=="native"): raise RuntimeError("unexpected admission")
            report[mode+"_sites"]=sites
            exe=path.with_suffix("")
            compile_command(["gcc","-O2","-I"+a.include,"-L"+a.lib,str(c),"-o",str(exe),"-lick"],d)
            commands[mode]=[str(exe),"+wimpmode"]
        rows={k:[] for k in commands}
        for i in range(a.repeats):
            keys=list(commands);k=i%len(keys)
            for mode in keys[k:]+keys[:k]:
                out,sample=run(commands[mode],d,30,measure)
                if out!=expected: raise RuntimeError(f"{mode} oracle mismatch")
                rows[mode].append(sample)
        for mode,samples in rows.items():
            row={"mode":mode,"samples":samples,
                 "median_cpu_seconds":statistics.median(s["cpu_seconds"] for s in samples),
                 "median_wall_ns":statistics.median(s["wall_ns"] for s in samples)}
            report["results"].append(row);print(mode,row["median_cpu_seconds"],flush=True)
    a.output.write_text(json.dumps(report,indent=2)+"\n")

if __name__=="__main__":
    main()
