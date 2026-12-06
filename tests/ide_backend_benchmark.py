"""Bounded backend IDE latency sampling; no network or real providers."""
import argparse
import json
import math
from pathlib import Path
import statistics
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import local_ide as ide

def stats(samples):
    return {"n":len(samples), "p50_ms":round(statistics.median(samples),2),
            "p95_ms":round(sorted(samples)[math.ceil(.95*len(samples))-1],2),
            "samples_ms":samples}

def measure(runner, mode, profile, edit=None, expected_hit=None):
    start=time.monotonic()
    source=ide.DEMO_SOURCE if profile=="synthetic" else ide.STARTER
    if edit is not None:
        source=source.replace("#42", "#"+str(edit))
    result=runner.job({"id":"a"*32,"mode":mode,"source":source,"stdin":"","profile":profile})
    if result["status"] != ("compiled" if mode=="compile" else "completed"):
        raise RuntimeError("Benchmark job failed: "+result["status"])
    if expected_hit is not None and result.get("artifact_cache_hit") != expected_hit:
        raise RuntimeError("Unexpected executable cache state")
    return round((time.monotonic()-start)*1000,2)

def benchmark(compiler,cold,warm,profile="plain"):
    result={}
    for mode in ("compile","run"):
        a=[]
        for _ in range(cold):
            runner=ide.Runner(compiler)
            try:
                runner.preflight()
                a.append(measure(runner,mode,profile))
            finally:
                runner.close()
        runner=ide.Runner(compiler)
        try:
            runner.preflight()
            measure(runner,mode,profile)
            distinct = profile=="synthetic"
            b=[measure(runner,mode,profile,edit=43+i if distinct else None,
                       expected_hit=False if distinct else None) for i in range(warm)]
        finally:
            runner.close()
        result[mode]={"cold":stats(a),"warm":stats(b)}
    if profile=="synthetic":
        runner=ide.Runner(compiler)
        try:
            runner.preflight()
            measure(runner,"compile",profile)
            result["same_source_run"]={"warm":stats([measure(runner,"run",profile,
                 expected_hit=True if runner.toolchain else None) for _ in range(warm)])}
        finally:
            runner.close()
    return {"profile":profile,"backend_only":result,"definition":"fresh Runner cold, OS cache unchanged; job start to diagnostics/completed output; excludes HTTP and debounce; synthetic warm compile/run use distinct edits; same_source_run separate"}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--compiler",required=True)
    p.add_argument("--profile",choices=("plain","synthetic"),default="plain")
    p.add_argument("--cold",type=int,default=3)
    p.add_argument("--warm",type=int,default=5)
    args=p.parse_args()
    if not (1<=args.cold<=10 and 1<=args.warm<=20):
        p.error("Use bounded sample counts")
    print(json.dumps(benchmark(args.compiler,args.cold,args.warm,args.profile)))
