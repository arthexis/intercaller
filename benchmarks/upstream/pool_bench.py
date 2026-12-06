"""Isolated stock-vs-patched C-INTERCAL 0.30 experiment (Linux/GNU ld)."""
import argparse
import hashlib
import json
import os
import itertools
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

HERE=Path(__file__).resolve().parent
SOURCE_SHA="c0485cbdcb9716489fb57e2693ae2f9265222e5dbc2d61829b6444f27472bf0b"
WRAP="-Wl,--wrap=malloc,--wrap=calloc,--wrap=realloc,--wrap=free"

def execute(cmd,d,timeout=30):
    return subprocess.run(cmd,cwd=d,timeout=timeout,capture_output=True,check=True)

def compare_fixture(ick,cc,d,base,objects,source_path,flags,library,expected=None):
    path=d/source_path.name
    shutil.copyfile(source_path,path)
    compile_command([ick,"-b",*flags,"-c",path.name],d)
    outputs={}
    for mode,obj in objects.items():
        exe=d/(path.stem+"-"+mode)
        compile_command([*base,str(path.with_suffix(".c")),str(obj),"-o",str(exe),library],d)
        result=execute([str(exe),"+wimpmode"],d)
        outputs[mode]=result.stdout
    if outputs["stock"]!=outputs["pool"] or (expected is not None and outputs["stock"]!=expected):
        raise RuntimeError(f"fixture mismatch: {path.name}")
    if path.name=="permute.i":
        values=list(map(int,outputs["stock"].splitlines()))
        groups=[tuple(values[i:i+6]) for i in range(0,len(values),7)]
        if len(values)!=5040 or any(x!=30 for x in values[6::7]) or set(groups)!=set(itertools.permutations(range(1,7))):
            raise RuntimeError("permutation oracle mismatch")
    return {"fixture":path.name,"flags":flags,"lines":len(outputs["stock"].splitlines()),
            "sha256":hashlib.sha256(outputs["stock"]).hexdigest()}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",type=Path,required=True,help="extracted stock upstream 0.30 tree")
    p.add_argument("--ick",default="ick")
    p.add_argument("--cc",default="gcc")
    p.add_argument("--include",default=os.environ.get("ICKINCLUDEDIR"))
    p.add_argument("--lib",default=os.environ.get("ICKLIBDIR"))
    p.add_argument("--smoke",action="store_true")
    p.add_argument("--case",action="append",choices=("control","arithmetic","scalar-stash","stash","alias"))
    p.add_argument("--repeats",type=int,default=3)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    if not a.include or not a.lib or not 1<=a.repeats<=9:
        p.error("include/lib and 1..9 repeats required")
    upstream=a.source.resolve()
    original=upstream/"src/cesspool.c"
    if hashlib.sha256(original.read_bytes()).hexdigest()!=SOURCE_SHA:
        p.error("unsupported cesspool.c source hash")
    ick,cc=(str(Path(shutil.which(x) or x).resolve()) for x in (a.ick,a.cc))
    base=[cc,"-O2","-I"+a.include,"-L"+a.lib]
    report={"revision":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
            "compiler_sha256":hashlib.sha256(Path(ick).read_bytes()).hexdigest(),
            "stock_source_sha256":SOURCE_SHA,"load_average":os.getloadavg(),
            "platform":os.uname().machine,"fixtures":[],"results":[]}
    with tempfile.TemporaryDirectory(prefix="intercaller-pool-") as tmp:
        d=Path(tmp)
        patched=d/"src/cesspool.c"
        patched.parent.mkdir()
        shutil.copyfile(original,patched)
        execute(["patch","-p1","-i",str(HERE/"scalar-stash-cache.patch")],d)
        objects={}
        for mode,path in (("stock",original),("pool",patched)):
            obj=d/(mode+".o")
            compile_command([cc,"-O2","-I"+a.include,"-I"+str(upstream/"src"),"-c",str(path),"-o",str(obj)],d)
            objects[mode]=obj
        measure=d/"measure"
        compile_command([cc,"-O2",str(ROOT/"benchmarks/measure.c"),"-o",str(measure)],d)
        report["stash_contract"]={}
        for mode,obj in objects.items():
            exe=d/("contract-"+mode)
            compile_command([*base,str(HERE/"stash_contract.c"),str(obj),str(ROOT/"benchmarks/alloc_probe.c"),WRAP,"-o",str(exe),"-lick"],d)
            proc=execute([str(exe)],d)
            assert proc.stdout==b"stash contract passed\n"
            alloc=json.loads(next(x[6:] for x in proc.stderr.splitlines() if x.startswith(b"ALLOC ")))
            # Three rounds of 300 active boxes + metadata reset. At most 64
            # retained across rounds; reset must release every retained box.
            expected=903 if mode=="stock" else 772
            if alloc["malloc"]!=expected or alloc["free_nonnull"]!=expected:
                raise RuntimeError(f"cache bound/reset mismatch: {mode}: {alloc}")
            report["stash_contract"][mode]=alloc
        for name,flags,lib in (("ignorret.i",[],"-lick"),("ignorearray.i",[],"-lick"),("permute.i",["-m"],"-lickmt")):
            report["fixtures"].append(compare_fixture(ick,cc,d,base,objects,upstream/"pit/tests"/name,flags,lib))
        report["fixtures"].append(compare_fixture(ick,cc,d,base,objects,HERE/"alias-restore.i",["-Of"],"-lick",b"11\n21\n11\n"))
        path=d/"underflow.i"
        shutil.copyfile(HERE/path.name,path)
        compile_command([ick,"-b","-c",path.name],d)
        errors=[]
        for mode,obj in objects.items():
            exe=d/("underflow-"+mode)
            compile_command([*base,str(path.with_suffix(".c")),str(obj),"-o",str(exe),"-lick"],d)
            proc=subprocess.run([str(exe),"+wimpmode"],cwd=d,capture_output=True,timeout=30)
            if not proc.returncode or b"ICL436I" not in proc.stderr:
                raise RuntimeError("expected empty-stash error")
            errors.append(proc.returncode)
        if errors[0]!=errors[1]: raise RuntimeError("underflow status mismatch")
        report["fixtures"].append({"fixture":"underflow.i","error":"ICL436I","exit":errors[0]})
        exe=d/"select-contract"
        compile_command([*base,str(HERE/"select_contract.c"),str(ROOT/"benchmarks/select_probe.c"),
                         "-Wl,--wrap=ick_iselect","-o",str(exe),"-lick"],d)
        report["select_contract"]=execute([str(exe)],d).stdout.decode().strip()
        n=20 if a.smoke else 20000
        batches=25
        count=n*batches
        for case in a.case or ("control","arithmetic","scalar-stash","stash","alias"):
            path=d/(case+".i")
            path.write_text(source(case,n,batches=batches))
            compile_command([ick,"-b","-Of","-c",path.name],d)
            expected=oracle(case,count)
            commands={}
            for mode,obj in objects.items():
                exe=d/(case+"-"+mode)
                compile_command([*base,str(path.with_suffix(".c")),str(obj),"-o",str(exe),"-lick"],d)
                commands[mode]=[str(exe),"+wimpmode"]
            samples={m:[] for m in objects}
            for i in range(a.repeats):
                modes=list(objects)
                if i%2: modes.reverse()
                for mode in modes:
                    out,sample=run(commands[mode],d,30,measure)
                    if out!=expected: raise RuntimeError(f"{case}/{mode} checksum")
                    samples[mode].append(sample)
            for mode,obj in objects.items():
                exe=d/"alloc"
                compile_command([*base,str(path.with_suffix(".c")),str(obj),str(ROOT/"benchmarks/alloc_probe.c"),
                                 WRAP,"-o",str(exe),"-lick"],d)
                p=execute([str(exe),"+wimpmode"],d)
                lines=[line[6:] for line in p.stderr.splitlines() if line.startswith(b"ALLOC ")]
                if p.stdout!=expected or len(lines)!=1: raise RuntimeError("allocation probe mismatch")
                row=dict(case=case,implementation=mode,iterations=count,samples=samples[mode],
                         median_wall_ns=statistics.median(x["wall_ns"] for x in samples[mode]),
                         median_cpu_seconds=statistics.median(x["cpu_seconds"] for x in samples[mode]),
                         allocations=json.loads(lines[0]))
                report["results"].append(row)
                print(case,mode,row["median_cpu_seconds"],row["allocations"]["malloc"],flush=True)
    a.output.write_text(json.dumps(report,indent=2)+"\n")

if __name__=="__main__":
    main()
