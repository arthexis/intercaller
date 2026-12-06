"""Differential contracts for the actual patched compiler, not C rewriting."""
import argparse
import json
import os
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ick_source import source
from run import compile_command
from native_lower import boundary_source

HERE=Path(__file__).resolve().parent

def polite(lines):
    return "\n".join(line.replace("DO ","PLEASE DO ",1) if i%4==0 else line
                     for i,line in enumerate(lines))+"\n"

def random_program(seed=523, pairs=64):
    rng=random.Random(seed)
    lines,values=[],[]
    for _ in range(pairs):
        a,b=rng.randrange(65536),rng.randrange(65536)
        label=rng.choice((1009,1010))
        lines += [f"DO .1 <- #{a}",f"DO .2 <- #{b}","DO .4 <- #123",
                  "DO .5 <- #222","DO .6 <- #333","DO STASH .4",
                  f"DO ({label}) NEXT","DO READ OUT .1 + .2 + .3 + .4 + .5 + .6",
                  "DO RETRIEVE .4","DO READ OUT .4"]
        values += [a,b,(a+b if label==1009 else a-b)&65535,
                   1+int(a+b>65535) if label==1009 else 123,222,333,123]
    return polite(lines+["DO GIVE UP"]), "".join(f"{v}\n" for v in values).encode()

def deep_program(depth):
    lines=["DO .1 <- #12","DO .2 <- #13","DO (21000) NEXT","DO READ OUT .3","DO GIVE UP"]
    for i in range(depth):
        target=1009 if i==depth-1 else 21001+i
        lines += [f"({21000+i}) DO ({target}) NEXT","DO RESUME #1"]
    return polite(lines+["DO GIVE UP"])

def compile_run(ick,base,d,text,flags,syslib,lib="-lick"):
    path=d/"program.i";path.write_text(text)
    env=dict(os.environ,ICKSYSDIR=str(syslib.parent))
    p=subprocess.run([ick,*flags,"-c",path.name],cwd=d,env=env,capture_output=True,timeout=30)
    if p.returncode: raise RuntimeError(p.stderr.decode(errors="replace"))
    c=path.with_suffix(".c")
    sites=c.read_text().count("/* guarded native syslib ")
    exe=d/"program"
    compile_command([*base,str(c),"-o",str(exe),lib],d)
    p=subprocess.run([str(exe),"+wimpmode"],cwd=d,capture_output=True,timeout=30)
    return sites,(p.returncode,p.stdout,re.findall(rb"ICL[0-9]+I[^\n]*",p.stderr))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ick",type=Path,required=True)
    p.add_argument("--include",required=True)
    p.add_argument("--lib",required=True)
    p.add_argument("--syslib",type=Path,required=True)
    p.add_argument("--source",type=Path,required=True)
    p.add_argument("--part",choices=("positive","negative","deep","options"),required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    ick=str(a.ick.resolve());syslib=a.syslib.resolve()
    base=["gcc","-O2","-I"+a.include,"-L"+a.lib]
    fixtures=[]
    if a.part=="positive":
        t,e=random_program()
        b,be=boundary_source()
        fixtures=[("random",t,True,e,["-b","-Of"],"-lick"),
                  ("boundary",b,True,be,["-b","-Of"],"-lick"),
                  ("arithmetic",source("arithmetic",20,batches=25),True,b"1500\n",["-b","-Of"],"-lick")]
    elif a.part=="deep":
        fixtures=[("depth72",deep_program(72),True,b"25\n",["-b","-Of"],"-lick"),
                  ("depth80",deep_program(80),True,None,["-b","-Of"],"-lick")]
    elif a.part=="options":
        t=source("arithmetic",20,batches=25)
        fixtures=[("no-flow-opt",t,False,b"1500\n",["-b","-O"],"-lick"),
                  ("printflow",t,False,b"1500\n",["-b","-Of","-w"],"-lick"),
                  ("backtracking",(a.source/"pit/tests/permute.i").read_text(),False,None,["-b","-m"],"-lickmt")]
    else:
        for path in sorted((HERE/"arithmetic-fixtures").glob("*.i")):
            fixtures.append((path.stem,path.read_text(),path.stem in ("overflow","multiply-overflow"),None,["-b","-Of"],"-lick"))
        fixtures += [("alias",source("alias",20,batches=25),False,b"500\n",["-b","-Of"],"-lick")]
    rows=[]
    with tempfile.TemporaryDirectory(prefix="ick-contract-") as tmp:
        d=Path(tmp)
        for name,t,eligible,expected,flags,lib in fixtures:
            stock=compile_run(ick,base,d,t,flags,syslib,lib)
            opt=compile_run(ick,base,d,t,[*flags,"-N"],syslib,lib)
            if stock[0] or bool(opt[0])!=eligible or stock[1]!=opt[1]:
                raise RuntimeError(f"{name} differential mismatch: {stock!r} {opt!r}")
            rc,out,errors=opt[1]
            if expected is not None and (rc!=0 or out!=expected):
                raise RuntimeError(f"{name}: oracle mismatch")
            if name=="backtracking" and len(out.splitlines())!=5040:
                raise RuntimeError("backtracking output count")
            if name in ("overflow","multiply-overflow") and not any(e.startswith(b"ICL000I") for e in errors):
                raise RuntimeError("expected original arithmetic overflow")
            if name=="depth80" and not any(e.startswith(b"ICL123I") for e in errors):
                raise RuntimeError("expected stock NEXT overflow")
            rows.append({"case":name,"sites":opt[0],"lines":len(out.splitlines()),
                         "exit":rc,"diagnostics":[x.decode() for x in errors]})
            print(rows[-1],flush=True)
        if a.part=="deep":
            # A byte-different installed library must be parsed normally.
            altered=d/"custom";altered.mkdir()
            path=altered/"syslib.i";path.write_bytes(syslib.read_bytes()+b"\n")
            t=source("arithmetic",20,batches=25)
            stock=compile_run(ick,base,d,t,["-b","-Of"],path)
            opt=compile_run(ick,base,d,t,["-b","-Of","-N"],path)
            if opt[0] or stock[1]!=opt[1] or opt[1][1]!=b"1500\n":
                raise RuntimeError("custom library rejection failed")
            rows.append({"case":"custom-library","sites":0,"lines":1})
            print(rows[-1],flush=True)
    a.output.write_text(json.dumps(rows,indent=2)+"\n")

if __name__=="__main__":
    main()
