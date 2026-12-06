"""Isolated paired O2/O0 profiling. Wall times and GCC child CPU are distinct."""
import argparse
import json
from pathlib import Path
import re
import sys
import tempfile
import threading
import time
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import local_ide as ide
from ide_backend_benchmark import stats
from ide_artifacts import synthetic_compile_command

def sample(runner,n,opt):
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)
        (path/"program.i").write_text(ide.DEMO_SOURCE.replace("#42",f"#{40+n}"))
        prefix=ide.native_prefix(tmp)
        cancel=threading.Event()
        def run(args):
            result=ide.bounded(prefix+args,cancel,12)
            assert result["status"]=="finished" and result["exit_code"]==0,result
            return result
        probe=run([runner.ick,"--syntax-metadata-private","program.i"])
        start=time.monotonic()
        f,g=ide.autoload.synthetic_registry(ide.DEMO_DIR/"identity.json",
            ide.DEMO_DIR/"identity-lock.json",ide.DEMO_DIR/"identity-policy.json")
        selected=ide.autoload.resolve(*ide.autoload.parse_metadata(probe["stdout"]),f,g)
        resolver=(time.monotonic()-start)*1000
        start=time.monotonic()
        err,binding,hit=runner.binding_cache.prepare(path,cancel,prefix,selected,g)
        assert err is None
        bind=(time.monotonic()-start)*1000
        command=synthetic_compile_command(path,binding,runner.toolchain)
        (path/"interactive-cc").write_text('''#!/bin/sh
if [ "$1" = "--std=c89" ]; then phase=preprocess; else phase=build; fi
start=$(date +%s%N)
/usr/bin/gcc -time "$@" -O'''+opt+''' -pipe
rc=$?
end=$(date +%s%N)
printf 'stage %s %s\\n' "$phase" "$(( (end-start)/1000000 ))" >&2
exit "$rc"
''')
        result=run(command)
        stderr=result["stderr"]
        wall={k:int(v) for k,v in re.findall(r"^stage (\w+) (\d+)$",stderr,re.M)}
        cpu=re.findall(r"^# (\S+) ([0-9.]+) ([0-9.]+)$",stderr,re.M)
        assert set(wall)=={"preprocess","build"} and any(k=="collect2" for k,_,_ in cpu),stderr
        cc1=[(float(u)+float(s))*1000 for k,u,s in cpu if k=="cc1"]
        assert len(cc1)==4,stderr
        link=sum((float(u)+float(s))*1000 for k,u,s in cpu if k=="collect2")
        assembler=sum((float(u)+float(s))*1000 for k,u,s in cpu if k=="as")
        execution=run(["./program","+wimpmode"])
        assert execution["stdout"]==f"{40+n}\n0\n0\n",execution
        return dict(parser=probe["elapsed_ms"],resolver=resolver,binding=bind,
            preprocess_wall=wall["preprocess"],c_compile_cpu=sum(cc1[1:]),
            assembly_cpu=assembler,link_cpu=link,build_wall=wall["build"],
            compiler_wall=result["elapsed_ms"])

def profile(compiler,repeats):
    runner=ide.Runner(compiler)
    runner.preflight()
    if not runner.toolchain:
        raise ValueError("Native metadata fixture required")
    samples={"O2":[],"O0":[]}
    try:
        for n in range(repeats+1):
            for opt in (("2","0") if n%2==0 else ("0","2")):
                row=sample(runner,n,opt)
                if n:
                    samples["O"+opt].append(row)
        return {opt:{k:stats([round(r[k],2) for r in rows]) for k in rows[0]}
                for opt,rows in samples.items()}
    finally:
        runner.close()

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--compiler",required=True)
    p.add_argument("--repeats",type=int,default=5)
    a=p.parse_args()
    if not 2<=a.repeats<=10:
        p.error("Use 2–10 paired samples")
    print(json.dumps(profile(a.compiler,a.repeats)))
