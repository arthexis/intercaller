"""Research lowering for exact generated templates, not a general compiler."""
import hashlib
import re
from ick_source import source

SYSLIB_SHA = "f538fb6d91706e7a5b87fb1e296c9c7b5eb94c9e5bd2b390d27b708c4aff9469"
CASES = ("arithmetic", "control", "scalar-stash", "stash", "direct-increment")

def boundary_source():
    pairs = [(0,0),(0,1),(1,0),(1,65535),(65535,1),(65535,65535),
             (32768,32768),(32767,1),(42,13),(13,42),(43690,21845)]
    lines, expected = [], []
    for a,b in pairs:
        for label in (1009,1010):
            lines += [f"DO .1 <- #{a}", f"DO .2 <- #{b}", "DO .3 <- #123",
                      "DO .4 <- #77", "DO .5 <- #55", "DO .6 <- #66",
                      "DO STASH .1 + .2 + .3 + .4 + .5 + .6",
                      f"DO ({label}) NEXT", "DO READ OUT .1 + .2 + .3 + .4 + .5 + .6",
                      "DO RETRIEVE .1 + .2 + .3 + .4 + .5 + .6",
                      "DO READ OUT .1 + .2 + .3 + .4 + .5 + .6"]
            result = (a+b if label==1009 else a-b)&65535
            flag = (1+(a+b>65535)) if label==1009 else 77
            expected += [a,b,result,flag,55,66,a,b,123,77,55,66]
    lines += ["DO GIVE UP"]
    return ("\n".join(s.replace("DO ","PLEASE DO ",1) if i%4==0 else s
                      for i,s in enumerate(lines))+"\n",
            "".join(f"{v}\n" for v in expected).encode())

def lower(text, generated, *, case, n, batches, syslib):
    """Return (C, call count). Reject unrecognized source, library or shapes."""
    if hashlib.sha256(syslib).hexdigest()!=SYSLIB_SHA:
        return generated,0
    template = boundary_source()[0] if case=="boundary" else (
        source(case,n,batches=batches) if case in CASES and
        1<=n<=65535 and 1<=batches<=65535 else None)
    if text!=template or template is None:
        return generated,0
    if not re.search(r"^int ick_Base = 2;$", generated, re.M):
        return generated,0
    mapping = dict((int(a),int(b)) for a,b in
                   re.findall(r"/\* ick_ONESPOT (\d+) -> (\d+) \*/",generated))
    if not {1,2,3,4,5,6}<=mapping.keys():
        return generated,0
    count=0
    a,b,c,d,e,f=(mapping[i] for i in range(1,7))
    def replace(m):
        nonlocal count
        label=m.group(2)
        if int(m.group(3))>len(text.splitlines()):
            return m.group(0)
        guards=" || ".join(f"ick_oneforget[{i}]" for i in (a,b,c,d,e,f))
        calc=(f"unsigned long sum=(unsigned long)ick_onespots[{a}]+ick_onespots[{b}]; "
              f"ick_onespots[{c}]=(ick_type16)sum; "
              f"ick_onespots[{d}]=sum>65535UL?2:1;" if label=="1009" else
              f"ick_onespots[{c}]=(ick_type16)(ick_onespots[{a}]-ick_onespots[{b}]);")
        count+=1
        return (m.group(1)+f"if(ICK_BENCH_FORCE_STOCK || ick_printflow || ick_nextindex > 64 || {guards}) {{ "+
                f"ick_pushnext({m.group(3)}); goto L{label}; }} "+
                f"else {{ {calc} }} }} case {m.group(3)}:;{{;")
    pattern=r"(/\* (?:PLEASE )?DO \((1009|1010)\) NEXT \*/\s*ick_lineno = \d+;\s*\{\s*)ick_pushnext\((\d+)\); goto L\2;\} case \3:;\{;"
    result=re.sub(pattern,replace,generated)
    expected_count=len(re.findall(r"\bDO \((?:1009|1010)\) NEXT\b",text))
    return ("#ifndef ICK_BENCH_FORCE_STOCK\n#define ICK_BENCH_FORCE_STOCK 0\n#endif\n"+result,count) if count==expected_count and count else (generated,0)
