"""Controlled source-template lowering and combined-runtime experiments."""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ick_source import source
from steady import oracle
from run import ROOT, compile_command, run
from pool_bench import SOURCE_SHA, execute, WRAP
from native_lower import lower, boundary_source, SYSLIB_SHA

HERE=Path(__file__).resolve().parent
SYS_C_SHA="0151b31436e97273b9f0222caca10e5b02f19d1e86094281cfaf26cdbd52fcf0"
SELECT=[str(ROOT/"benchmarks/select_probe.c"),"-Wl,--wrap=ick_iselect"]

def build_pair(cc,base,d,upstream):
    original=upstream/"src/cesspool.c"
    if hashlib.sha256(original.read_bytes()).hexdigest()!=SOURCE_SHA:
        raise ValueError("unsupported upstream cesspool.c")
    patched=d/"src/cesspool.c"
    patched.parent.mkdir()
    shutil.copyfile(original,patched)
    execute(["patch","-p1","-i",str(HERE/"scalar-stash-cache.patch")],d)
    objects={}
    for mode,path in (("stock",original),("pool",patched)):
        obj=d/(mode+".o")
        compile_command([*base,"-I"+str(upstream/"src"),"-c",str(path),"-o",str(obj)],d)
        objects[mode]=obj
    return objects

def compile_i(ick,d,path,flags=("-Of",)):
    compile_command([ick,"-b",*flags,"-c",path.name],d)
    return path.with_suffix(".c")

def link(base,d,c,obj,extra,exe,library="-lick"):
    compile_command([*base,str(c),str(obj),*extra,"-o",str(exe),library],d)
    return [str(exe),"+wimpmode"]

def output(cmd,d):
    return execute(cmd,d).stdout

def check_contract(ick,base,d,objects,syslib,upstream,part="all"):
    report=[]
    if part in ("all","boundary"):
        path=d/"boundary.i"
        text,expected=boundary_source()
        path.write_text(text)
        c=compile_i(ick,d,path)
        generated=c.read_text()
        modified,count=lower(text,generated,case="boundary",n=1,batches=1,syslib=syslib)
        if count!=22: raise RuntimeError("boundary lowering count")
        dest=d/"boundary-lowered.c"
        dest.write_text(modified)
        for name,src,obj,extra in (("stock",c,objects["stock"],[]),
            ("combined",c,objects["pool"],SELECT),
            ("native",dest,objects["stock"],[]),
            ("native-combined",dest,objects["pool"],SELECT),
            ("forced-fallback",dest,objects["stock"],["-DICK_BENCH_FORCE_STOCK=1"])):
            cmd=link(base,d,src,obj,extra,d/("boundary-"+name))
            if output(cmd,d)!=expected: raise RuntimeError(name+" boundary mismatch")
            report.append({"fixture":"boundary","variant":name,"lines":264,"lowered_sites":count if src==dest else 0})
        # Refuse other source even if paired with an otherwise recognized C file.
        for suffix in ("DO IGNORE .4","DO .1 <- .2/.3","DO COME FROM (1009)",
                       "DO ABSTAIN FROM (1005)","DO (1001) NEXT","MAYBE DO GIVE UP",
                       "DO (1000) NEXT","DO RESUME #2"):
            if lower(text+suffix+"\n",generated,case="boundary",n=1,batches=1,syslib=syslib)!=(generated,0):
                raise RuntimeError("unsafe template accepted")
        if lower(text,generated,case="boundary",n=1,batches=1,syslib=b"wrong")!=(generated,0):
            raise RuntimeError("wrong library accepted")
        report.append({"fixture":"admission","rejected":9})
    # Actual stock-vs-combined execution on programs excluded from lowering.
    if part in ("all","control"):
        fixtures={
            "ignored.i":(b"0\n99\n88\n0\n1\n",0,None),
            "overflow.i":(b"",0,b"ICL000I"),
            "come-from.i":(b"123\n",0,None),
            "abstain.i":(b"",180,b"ICL436I"),
            "next-resume.i":(b"25\n",0,None),
        }
        for name,(expected,rc,error) in fixtures.items():
            path=d/name
            shutil.copyfile(HERE/"arithmetic-fixtures"/name,path)
            c=compile_i(ick,d,path)
            original=c.read_text()
            if lower(path.read_text(),original,case="boundary",n=1,batches=1,syslib=syslib)!=(original,0):
                raise RuntimeError("fixture admitted to lowering")
            results=[]
            for variant,obj,extra in (("stock",objects["stock"],[]),("combined",objects["pool"],SELECT)):
                cmd=link(base,d,c,obj,extra,d/(path.stem+"-"+variant))
                proc=subprocess.run(cmd,cwd=d,capture_output=True,timeout=30)
                errors=re.findall(rb"ICL[0-9]+I[^\n]*",proc.stderr)
                if proc.stdout!=expected or proc.returncode!=rc or (error and not any(x.startswith(error) for x in errors)):
                    raise RuntimeError(f"{name}/{variant}: {proc.returncode} {proc.stdout!r} {errors!r}")
                results.append(errors)
            if results[0]!=results[1]: raise RuntimeError("diagnostic mismatch")
            report.append({"fixture":name,"variants":["stock","combined"],"returncode":rc,
                           "stdout":expected.decode(),"diagnostics":[x.decode() for x in results[0]]})
    # The cooperative backtracker also uses the patched runtime.
    if part in ("all","backtracking"):
        path=d/"permute.i"; shutil.copyfile(upstream/"pit/tests/permute.i",path)
        c=compile_i(ick,d,path,flags=("-m",))
        results=[]
        for variant,obj,extra in (("stock",objects["stock"],[]),("combined",objects["pool"],SELECT)):
            cmd=link(base,d,c,obj,extra,d/("permute-"+variant),"-lickmt")
            results.append(output(cmd,d))
        if results[0]!=results[1] or len(results[0].splitlines())!=5040:
            raise RuntimeError("combined backtracking mismatch")
        report.append({"fixture":"permute.i","variants":["stock","combined"],"lines":5040})
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",type=Path,required=True)
    p.add_argument("--ick",default="ick")
    p.add_argument("--cc",default="gcc")
    p.add_argument("--include",default=os.environ.get("ICKINCLUDEDIR"))
    p.add_argument("--lib",default=os.environ.get("ICKLIBDIR"))
    p.add_argument("--syslib",type=Path,required=True,help="actual syslib.i used by ick")
    p.add_argument("--case",choices=("arithmetic","alias","stash"),default="arithmetic")
    p.add_argument("--smoke",action="store_true")
    p.add_argument("--contracts",action="store_true")
    p.add_argument("--contract-only",choices=("boundary","control","backtracking"))
    p.add_argument("--repeats",type=int,default=3)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    if not a.include or not a.lib or not 1<=a.repeats<=9: p.error("include/lib and 1..9 repeats")
    up=a.source.resolve()
    syslib=a.syslib.resolve().read_bytes()
    if hashlib.sha256(syslib).hexdigest()!=SYSLIB_SHA: p.error("unsupported syslib")
    sysc=up/"pit/explib/syslibc.c"
    if hashlib.sha256(sysc.read_bytes()).hexdigest()!=SYS_C_SHA: p.error("unsupported syslibc")
    os.environ["ICKSYSDIR"]=str(a.syslib.resolve().parent)
    cc,ick=(str(Path(shutil.which(x) or x).resolve()) for x in (a.cc,a.ick))
    base=[cc,"-O2","-I"+a.include,"-L"+a.lib]
    report={"revision":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
            "platform":os.uname().machine,"load_average":os.getloadavg(),"case":a.case,
            "compiler_sha256":hashlib.sha256(Path(ick).read_bytes()).hexdigest(),
            "syslib_sha256":SYSLIB_SHA,"syslibc_sha256":SYS_C_SHA,"results":[]}
    with tempfile.TemporaryDirectory(prefix="intercaller-native-") as tmp:
        d=Path(tmp)
        objs=build_pair(cc,base,d,up)
        measure=d/"measure"
        compile_command([cc,"-O2",str(ROOT/"benchmarks/measure.c"),"-o",str(measure)],d)
        if a.contract_only:
            report["contracts"]=check_contract(ick,base,d,objs,syslib,up,a.contract_only)
            a.output.write_text(json.dumps(report,indent=2)+"\n")
            print(json.dumps(report["contracts"]),flush=True)
            return
        if a.contracts: report["contracts"]=check_contract(ick,base,d,objs,syslib,up)
        n=20 if a.smoke else 20000
        count=n*25
        text=source(a.case,n,batches=25)
        expected=oracle(a.case,count)
        path=d/"kernel.i";path.write_text(text)
        c=compile_i(ick,d,path)
        modified,sites=lower(text,c.read_text(),case=a.case,n=n,batches=25,syslib=syslib)
        lowered=d/"lowered.c";lowered.write_text(modified)
        if (a.case=="alias") != (sites==0): raise RuntimeError("lowering admission")
        report["lowered_sites"]=sites
        baseline=d/"c-baseline"
        compile_command([cc,"-O2",str(ROOT/"benchmarks/baseline.c"),"-o",str(baseline)],d)
        commands={"c":[str(baseline),a.case,str(count)],
                  "cpython":[sys.executable,str(ROOT/"benchmarks/baseline.py"),a.case,str(count)]}
        variants=[("stock",c,objs["stock"],[]),("pool",c,objs["pool"],[]),
                  ("select",c,objs["stock"],SELECT),("combined",c,objs["pool"],SELECT)]
        if sites: variants += [("lowered",lowered,objs["stock"],[]),
                               ("lowered-combined",lowered,objs["pool"],SELECT)]
        for name,src,obj,extra in variants:
            commands[name]=link(base,d,src,obj,extra,d/name)
        if a.case=="arithmetic":
            ext=d/"external.i";ext.write_text("DO .4 <- #0\n"+text)
            shutil.copyfile(sysc,d/"syslibc.c")
            compile_command([ick,"-b","-eE",ext.name,"syslibc.c"],d)
            commands["upstream-syslibc"]=[str(d/"external"),"+wimpmode"]
        rows={k:[] for k in commands}
        for i in range(a.repeats):
            names=list(commands); k=i%len(names)
            for name in names[k:]+names[:k]:
                out,s=run(commands[name],d,30,measure)
                if out!=expected: raise RuntimeError(f"{name} output mismatch: {out!r}")
                rows[name].append(s)
        for name,samples in rows.items():
            r={"implementation":name,"iterations":count,"samples":samples,
               "median_cpu_seconds":statistics.median(x["cpu_seconds"] for x in samples),
               "median_wall_ns":statistics.median(x["wall_ns"] for x in samples)}
            report["results"].append(r)
            print(name,r["median_cpu_seconds"],flush=True)
    a.output.write_text(json.dumps(report,indent=2)+"\n")

if __name__=="__main__":
    main()
