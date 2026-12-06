"""Native INTERCAL against the synthetic federated gateway in both protocol modes."""
from pathlib import Path
import subprocess
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from test_federation import FederationTests
import intercaller as ic

SOURCE="""DO :1 <- #1
DO :8 <- #0
PLEASE DO .9 <- #99
DO .10 <- #99
DO (16000) NEXT
DO :1 <- :8
PLEASE DO (16080) NEXT
DO :1 <- :8
DO (16081) NEXT
DO READ OUT :8 + .9
PLEASE DO :1 <- #1
DO (16002) NEXT
DO :1 <- :8
DO (16080) NEXT
PLEASE DO :1 <- :8
DO (16082) NEXT
DO READ OUT :8 + .9
DO GIVE UP
"""
for version in ("2025-03-26","2026-07-28"):
    t=FederationTests()
    try:
        t.setUp()
        t.endpoint["protocol"]=version
        s,fs=t.session()
        s.close()
        base=t.base
        policy=base/"policy.json";manifest=base/"lock.json"
        (base/"bindings.c").write_text(ic.generate(list(fs.values()),policy,python="/usr/bin/python3"))
        (base/"demo.i").write_text(SOURCE)
        subprocess.run(["ick","-b","-e","demo.i","bindings.c"],cwd=base,check=True)
        output=subprocess.run(["/usr/bin/python3",str(ROOT/"session_runtime.py"),"--manifest",str(manifest),"--policy",str(policy),"--","./demo","+wimpmode"],cwd=base,check=True,stdout=subprocess.PIPE,text=True,timeout=30)
        assert output.stdout=="3\n0\n1\n0\n",output.stdout
        assert [x["name"] for x in t.calls()]==["agentops__status","odoo__crm_stage_list"],t.calls()
        assert "fixture-read" not in (base/"bindings.c").read_text()
        print("Native synthetic federation passed:",version)
    finally:
        t.doCleanups()
