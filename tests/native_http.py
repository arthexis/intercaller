"""Compiled INTERCAL round trips against synthetic HTTP endpoints, both protocol eras."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import intercaller as ic
from mcp_stdio import lock

SOURCE="""DO :1 <- #1
DO :8 <- #0
PLEASE DO .9 <- #99
DO .10 <- #99
DO :2 <- #0
DO (16000) NEXT
PLEASE READ OUT .9 + .10
DO :2 <- :8
DO :1 <- :2
PLEASE DO (16080) NEXT
DO :1 <- :8
DO (16081) NEXT
DO READ OUT :8 + .9
PLEASE DO :1 <- #1
DO (16000) NEXT
DO READ OUT .9
DO GIVE UP
"""
def run(base,protocol):
    token=base/"token"
    token.write_text("fixture-token\n")
    token.chmod(0o600)
    server=subprocess.Popen(["/usr/bin/python3",str(ROOT/"tests/fixtures/mcp_http_server.py"),str(base)],stdout=subprocess.PIPE,text=True)
    try:
        port=int(server.stdout.readline())
        endpoint={"url":f"http://127.0.0.1:{port}/mcp","protocol":protocol,
                  "timeout_ms":3000,"credential_file":str(token)}
        manifest=lock(endpoint,{"alpha":{"permission":"read","presets":{"1":{"value":41}}}})
        common={"argument":{"register":":1","min":1,"max":4294967295},"result":":8","permission":"read"}
        for i,(op,pointer) in enumerate([("subtree","/structuredContent"),("uint32","/value")]):
            manifest["functions"].append(dict(common,name=op,label=16080+i,transport={"type":"mcp-resource",
                "operation":op,"endpoint_sha256":ic.fingerprint(endpoint),"pointer":pointer}))
        path=base/"lock.json";path.write_text(ic.canonical(manifest))
        fs=ic.registry([path])
        policy=base/"policy.json";policy.write_text(ic.canonical({"version":1,"grants":{str(f["label"]):ic.grant_for(f) for f in fs}}))
        (base/"bindings.c").write_text(ic.generate(fs,policy,python="/usr/bin/python3"))
        (base/"demo.i").write_text(SOURCE)
        subprocess.run(["ick","-b","-e","demo.i","bindings.c"],cwd=base,check=True)
        (base/"mode").write_text("sse")
        result=subprocess.run(["/usr/bin/python3",str(ROOT/"session_runtime.py"),"--manifest",str(path),"--policy",str(policy),"--","./demo","+wimpmode"],cwd=base,check=True,stdout=subprocess.PIPE,text=True,timeout=30)
        assert result.stdout=="0\n0\n42\n0\n0\n",result.stdout
        rows=[json.loads(x) for x in (base/"http-calls.jsonl").read_text().splitlines()]
        methods=[(r["rpc"] or {}).get("method") for r in rows]
        assert methods.count("tools/call")==2,methods
        if protocol=="2025-11-25":
            assert methods.count("initialize")==2,methods
            assert sum(r["method"]=="DELETE" for r in rows)==2,rows
            calls=[r for r in rows if (r["rpc"] or {}).get("method")=="tools/call"]
            assert calls[0]["sid"]==calls[1]["sid"],calls
        else:
            assert "initialize" not in methods and all(r["sid"] is None for r in rows),rows
            assert not any(r["method"]=="DELETE" for r in rows),rows
        assert "fixture-token" not in (base/"bindings.c").read_text()
    finally:
        server.terminate()
        server.wait(timeout=5)
        server.stdout.close()

if __name__=="__main__":
    for protocol in ("2025-11-25","2026-07-28"):
        with tempfile.TemporaryDirectory() as tmp:
            run(Path(tmp),protocol)
            print("Native HTTP passed:",protocol)
