"""Repeated-size stock INTERCAL benchmarks, with separate diagnostic builds."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import sys
import tempfile

from ick_source import source
from run import ROOT, compile_command, run

CASES = ("arithmetic", "stash", "scalar-stash", "alias", "direct-increment", "control")
FLAGS = {"default": [], "Of": ["-Of"]}

def oracle(case, iterations):
    value = {"arithmetic":3, "stash":7, "scalar-stash":7,
             "alias":1, "direct-increment":1, "control":0}[case]
    return f"{(value*iterations)&65535}\n".encode()

def diagnostics(ick, cc, directory, path, flags, expected, include, lib):
    # Use stock generated C and the packaged static library, not a modified
    # compiler. Profiles are separate from uninstrumented timing.
    compile_command([ick, "-b", *flags, "-c", path.name], directory)
    c = path.with_suffix(".c")
    generated = c.read_text()
    counts = {name: len(re.findall(r"\b"+re.escape(name)+r"\s*\(", generated))
              for name in ("ICKSTASH", "ICKRETRIEVE", "ick_assign", "ick_pushnext",
                           "ick_resume", "ick_iselect", "ick_mingle")}
    base = [cc, "-O2", "-I"+include, "-L"+lib, str(c)]
    exe = directory/"profile"
    compile_command([*base, "-pg", "-o", str(exe), "-lick"], directory)
    gmon = directory/"gmon.out"
    gmon.unlink(missing_ok=True)
    p = subprocess.run([str(exe), "+wimpmode"], cwd=directory, capture_output=True, timeout=30, check=True)
    if p.stdout != expected or not gmon.exists():
        raise RuntimeError("profile output/gmon mismatch")
    profile = subprocess.check_output(["gprof","-b","-p",str(exe),str(gmon)], text=True, timeout=15)
    exe = directory/"allocation"
    compile_command([*base, str(ROOT/"benchmarks/alloc_probe.c"), "-o", str(exe),
                     "-Wl,--wrap=malloc,--wrap=calloc,--wrap=realloc,--wrap=free","-lick"], directory)
    p = subprocess.run([str(exe),"+wimpmode"], cwd=directory, capture_output=True, timeout=30, check=True)
    lines = [line[6:] for line in p.stderr.splitlines() if line.startswith(b"ALLOC ")]
    if p.stdout != expected or len(lines) != 1:
        raise RuntimeError("allocation probe output mismatch")
    return {"generated_c_bytes": len(generated.encode()), "static_call_sites": counts,
            "gprof_flat": profile, "allocations": json.loads(lines[0])}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--case", choices=CASES, action="append")
    p.add_argument("--mode", choices=FLAGS, action="append")
    p.add_argument("--smoke", action="store_true")
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--profile", action="store_true")
    p.add_argument("--include", default=os.environ.get("ICKINCLUDEDIR"))
    p.add_argument("--lib", default=os.environ.get("ICKLIBDIR"))
    p.add_argument("--ick", default="ick")
    p.add_argument("--cc", default="gcc")
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    if not 1 <= args.repeats <= 9:
        p.error("repeats must be 1..9")
    if args.profile and (not args.include or not args.lib or args.smoke):
        p.error("--profile requires full size and --include/--lib")
    ick, cc = (str(Path(shutil.which(x) or x).resolve()) for x in (args.ick,args.cc))
    n = 20 if args.smoke else 20000
    batches = [1,5,25]
    modes = args.mode or list(FLAGS)
    cases = args.case or list(CASES)
    report = {"schema":1,"revision":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
              "platform":os.uname().machine,"load_average":os.getloadavg(),
              "cpu_model":subprocess.check_output(["lscpu"],text=True).split("Model name:")[-1].splitlines()[0].strip(),
              "ick_sha256":hashlib.sha256(Path(ick).read_bytes()).hexdigest(),
              "python":sys.version,"cc":subprocess.check_output([cc,"--version"],text=True).splitlines()[0],
              "batch_size":n,"batches":batches,"repeats":args.repeats,"results":[],"startup":[],"diagnostics":[]}
    with tempfile.TemporaryDirectory(prefix="intercaller-steady-") as tmp:
        d = Path(tmp)
        measure, baseline = d/"measure", d/"baseline"
        compile_command([cc,"-O2",str(ROOT/"benchmarks/measure.c"),"-o",str(measure)],d)
        compile_command([cc,"-O2",str(ROOT/"benchmarks/baseline.c"),"-o",str(baseline)],d)
        for name in ["c","cpython",*modes]:
            if name in FLAGS:
                path = d/("start-"+name+".i")
                path.write_text(source("startup",1))
                compile_command([ick,"-b",*FLAGS[name],path.name],d)
                cmd = [str(path.with_suffix("")),"+wimpmode"]
            elif name == "c":
                cmd = [str(baseline),"startup","1"]
            else:
                cmd = [sys.executable,str(ROOT/"benchmarks/baseline.py"),"startup","1"]
            samples = [run(cmd,d,30,measure) for _ in range(args.repeats)]
            if any(out for out,_ in samples):
                raise RuntimeError("unexpected startup output")
            report["startup"].append({"implementation":name,"samples":[x for _,x in samples]})
        for case in cases:
            for batch in batches:
                count = n*batch
                expected = oracle(case,count)
                commands = []
                if case in ("arithmetic","stash","alias"):
                    commands += [("c",[str(baseline),case,str(count)]),
                                 ("cpython",[sys.executable,str(ROOT/"benchmarks/baseline.py"),case,str(count)])]
                paths = {}
                for mode in modes:
                    path = d/(f"{case}-{mode}-{batch}.i")
                    path.write_text(source(case,n,batches=batch))
                    compile_command([ick,"-b",*FLAGS[mode],path.name],d)
                    paths[mode] = path
                    commands.append((mode,[str(path.with_suffix("")),"+wimpmode"]))
                rows = {name:[] for name,_ in commands}
                for i in range(args.repeats):
                    k = i % len(commands)
                    for name, cmd in commands[k:]+commands[:k]:
                        out, sample = run(cmd,d,30,measure)
                        if out != expected:
                            raise RuntimeError(f"{case}/{name}/{count}: {out!r} != {expected!r}")
                        rows[name].append(sample)
                for name, samples in rows.items():
                    med = int(statistics.median(s["wall_ns"] for s in samples))
                    report["results"].append(dict(case=case,implementation=name,iterations=count,
                        output=expected.decode().strip(),samples=samples,median_wall_ns=med))
                    print(case,name,count,med,flush=True)
                if args.profile and batch == batches[-1]:
                    for mode,path in paths.items():
                        report["diagnostics"].append(dict(case=case,implementation=mode,iterations=count,
                            **diagnostics(ick,cc,d,path,FLAGS[mode],expected,args.include,args.lib)))
    # Endpoint slope removes a constant startup component. Not an internal clock.
    report["slopes"] = []
    for case in cases:
        for name in {r["implementation"] for r in report["results"] if r["case"]==case}:
            rows = sorted((r for r in report["results"] if r["case"]==case and r["implementation"]==name),
                          key=lambda r:r["iterations"])
            a,b=rows[0],rows[-1]
            report["slopes"].append(dict(case=case,implementation=name,
                ns_per_iteration=(b["median_wall_ns"]-a["median_wall_ns"])/(b["iterations"]-a["iterations"]),
                cpu_ns_per_iteration=1e9*(statistics.median(x["cpu_seconds"] for x in b["samples"])-
                    statistics.median(x["cpu_seconds"] for x in a["samples"]))/(b["iterations"]-a["iterations"])))
    report["slopes"].sort(key=lambda r:(r["case"],r["implementation"]))
    args.output.write_text(json.dumps(report,indent=2)+"\n")

if __name__ == "__main__":
    main()
