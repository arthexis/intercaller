"""Stock-vs-native full-register checks for expanded base-2 arithmetic."""
import argparse
import json
import random
from pathlib import Path
import tempfile
from compiler_contract import compile_run, polite

LABELS=(1000,1009,1010,1020,1030,1039,1040,1509,1510,1549,1550)

def constant(v):
    # MINGLE packs alternating bits, left operand into odd positions.
    a=sum(((v>>(2*i+1))&1)<<i for i in range(16))
    b=sum(((v>>(2*i))&1)<<i for i in range(16))
    return f"#{a}$#{b}"

def fixture(label, sample_pairs=None):
    wide=label>=1500
    mask=(1<<(32 if wide else 16))-1
    pairs=[(0,0),(0,1),(1,0),(mask,1),(1,mask),(mask,mask),
           (mask//2+1,2),(mask//2,1),(42,13),(13,42),
           (mask,mask//2+1),(mask//2+1,mask//2)]
    rng=random.Random(111+label)
    pairs += [(rng.randrange(mask+1),rng.randrange(mask+1)) for _ in range(12)]
    if sample_pairs is not None:
        pairs=sample_pairs
    lines=[]; expected=[]
    for a,b in pairs:
        if label==1000 and a+b>mask or label==1030 and a*b>mask:
            continue
        narrow=[11,22,33,44,55,66]
        large=[111,222,333,444,555]
        regs=large if wide else narrow
        regs[:2]=a,b
        lines += [f"DO .{i} <- #{v}" for i,v in enumerate(narrow,1)]
        lines += [f"DO :{i} <- {constant(v)}" for i,v in enumerate(large,1)]
        lines += ["DO STASH .4 + :4",f"DO ({label}) NEXT",
                  "DO READ OUT .1 + .2 + .3 + .4 + .5 + .6 + :1 + :2 + :3 + :4 + :5",
                  "DO RETRIEVE .4 + :4","DO READ OUT .4 + :4"]
        saved=(narrow[3],large[3])
        if label==1020:
            regs[0]=(a+1)&mask
        else:
            if label in (1000,1009,1509): value=a+b
            elif label in (1010,1510): value=a-b
            elif label in (1030,1039,1549): value=a*b
            else: value=a//b if b else 0
            regs[2]=value&mask
            if label in (1009,1039,1509,1549): regs[3]=1+int(value>mask)
        expected += narrow+large+list(saved)
    return polite(lines+["DO GIVE UP"]), "".join(f"{v}\n" for v in expected).encode()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ick",type=Path,required=True)
    p.add_argument("--include",required=True)
    p.add_argument("--lib",required=True)
    p.add_argument("--syslib",type=Path,required=True)
    p.add_argument("--label",type=int,choices=LABELS,action="append")
    p.add_argument("--mixed",action="store_true")
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    rows=[]
    with tempfile.TemporaryDirectory(prefix="ick-expanded-") as tmp:
        d=Path(tmp); base=["gcc","-O2","-I"+a.include,"-L"+a.lib]
        programs=[]
        if a.mixed:
            parts=[]; values=[]
            for label in (1000,1509,1030,1549,1040,1550,1020,1010,1510,1009,1039):
                mask=4294967295 if label>=1500 else 65535
                t,expected=fixture(label,[(42,13),(mask,0),(0,0)])
                parts.extend(t.splitlines()[:-1])
                values.append(expected)
            programs.append(("mixed","\n".join(parts+["DO GIVE UP"])+"\n",b"".join(values)))
        else:
            for label in a.label or LABELS:
                programs.append((label,*fixture(label)))
        for label,t,expected in programs:
            args=(str(a.ick.resolve()),base,d,t)
            stock=compile_run(*args,["-b","-Of"],a.syslib.resolve())
            native=compile_run(*args,["-b","-Of","-N"],a.syslib.resolve())
            if stock[0] or not native[0] or stock[1]!=native[1] or stock[1]!=(0,expected,[]):
                for i,(x,y,z) in enumerate(zip(stock[1][1].splitlines(),native[1][1].splitlines(),expected.splitlines())):
                    if x!=y or y!=z:
                        print("first mismatch",label,"pair",i//13,"register",i%13,x,y,z,flush=True)
                        break
                raise RuntimeError(f"label {label}: sites={native[0]}, stock exit={stock[1][0]}, native exit={native[1][0]}")
            row={"label":label,"sites":native[0],"values":len(expected.splitlines())}
            print(row,flush=True);rows.append(row)
    a.output.write_text(json.dumps(rows,indent=2)+"\n")

if __name__=="__main__":
    main()
