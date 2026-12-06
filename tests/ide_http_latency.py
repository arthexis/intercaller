"""Loopback HTTP + simulated debounce; not a browser or DOM benchmark."""
import argparse
import json
from pathlib import Path
import re
import sys
import threading
import time
import urllib.request
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import local_ide as ide
from ide_backend_benchmark import stats

def measure(compiler,repeats):
    r=ide.Runner(compiler)
    r.preflight()
    with ide.server(r) as server:
        t=threading.Thread(target=server.serve_forever,daemon=True)
        t.start()
        try:
            url="http://"+server.host
            opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
            page=opener.open(url+"/",timeout=5).read().decode()
            token=re.search(r'const token="([0-9a-f]+)"',page)[1]
            debounce=int(re.search(r"Compile on edit \((\d+) ms synthetic",page)[1])
            def call(mode,source,wait=False):
                start=time.monotonic()
                if wait: time.sleep(debounce/1000)
                body=json.dumps(dict(id="a"*32,mode=mode,source=source,stdin="",profile="synthetic")).encode()
                req=urllib.request.Request(url+"/job",data=body,headers={
                    "Content-Type":"application/json","Origin":url,"X-Intercaller-Session":token})
                with opener.open(req,timeout=20) as response:
                    result=json.load(response)
                return result,round((time.monotonic()-start)*1000,2)
            result,_=call("compile",ide.DEMO_SOURCE)
            assert result["status"]=="compiled",result
            edits=[]; runs=[]
            for n in range(repeats):
                source=ide.DEMO_SOURCE.replace("#42",f"#{43+n}")
                result,elapsed=call("compile",source,True)
                assert result["status"]=="compiled" and not result["artifact_cache_hit"],result
                assert set(result["helper_cache_hits"])=={"dispatch","binding"},result
                edits.append(elapsed)
                result,elapsed=call("run",source)
                assert result["status"]=="completed" and result["run"]["stdout"]==f"{43+n}\n0\n0\n",result
                assert result["artifact_cache_hit"],result
                runs.append(elapsed)
            return {"debounce_ms":debounce,"edit_to_http_diagnostic":stats(edits),
                    "same_source_run_to_http_output":stats(runs),
                    "definition":"actual loopback HTTP with simulated debounce, excludes browser/DOM"}
        finally:
            r.close()
            server.shutdown()
            t.join(3)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--compiler",required=True)
    p.add_argument("--repeats",type=int,default=10)
    a=p.parse_args()
    if not 2<=a.repeats<=20: p.error("Use 2–20 samples")
    print(json.dumps(measure(a.compiler,a.repeats)))
