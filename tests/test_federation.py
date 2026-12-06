import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from jsonschema import Draft202012Validator
import intercaller as ic
from mcp_stdio import lock,validator
from session_runtime import Session
ROOT=Path(__file__).resolve().parents[1]

class FederationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name)
        self.token=self.base/"token";self.token.write_text("fixture-read");self.token.chmod(0o600)
        self.server=subprocess.Popen(["/usr/bin/python3",str(ROOT/"tests/fixtures/federated_gateway.py"),str(self.base)],stdout=subprocess.PIPE,text=True)
        self.addCleanup(self.stop)
        self.endpoint={"url":f"http://127.0.0.1:{int(self.server.stdout.readline())}/mcp","protocol":"2025-03-26",
                       "timeout_ms":5000,"credential_file":str(self.token)}
        self.selection={
            "agentops__status":{"permission":"read","presets":{"1":{"node":"example-node"}}},
            "odoo__crm_stage_list":{"permission":"read","presets":{"1":{"limit":1}}},
            "odoo__crm_opportunity_search":{"permission":"read","presets":{"1":{"porsche_ticket":"123","limit":1}}}}
    def stop(self):
        self.server.terminate();self.server.wait(timeout=5);self.server.stdout.close()
    def calls(self):
        p=self.base/"calls.jsonl"
        return [r["params"] for r in map(json.loads,p.read_text().splitlines()) if r["method"]=="tools/call"] if p.exists() else []
    def session(self):
        m=lock(self.endpoint,self.selection)
        base={"argument":{"register":":1","min":1,"max":4294967295},"result":":8","permission":"read"}
        for i,(op,pointer) in enumerate([("parse_json","/content/0/text"),("uint32","/admission/capacity"),("uint32","/count")]):
            m["functions"].append(dict(base,name="helper_"+str(i),label=16080+i,transport={"type":"mcp-resource","operation":op,
                "endpoint_sha256":ic.fingerprint(self.endpoint),"pointer":pointer}))
        path=self.base/"lock.json";path.write_text(ic.canonical(m))
        Draft202012Validator(json.loads((ROOT/"schemas/provider.schema.json").read_text())).validate(m)
        fs=ic.registry([path]);p=self.base/"policy.json"
        p.write_text(ic.canonical({"version":1,"grants":{str(f["label"]):ic.grant_for(f) for f in fs}}))
        s=Session(fs,p);self.addCleanup(s.close)
        return s,{f["label"]:f for f in fs}
    def test_patterns(self):
        for p,good,bad in [("^[a-z][a-z0-9-]{1,63}$","example-node","GWAY"),("^[0-9]{1,12}$","123","x"),
                           (r"^\d{2}-\d{2}-\d{4}$","12-05-2026","12/05/2026")]:
            v=validator({"type":"object","properties":{"v":{"type":"string","pattern":p}}})
            self.assertTrue(v.is_valid({"v":good}));self.assertFalse(v.is_valid({"v":bad}))
        for p in ("^(a+)+$","^a{1,2}a{1,2}$","^a*$","^a{9999}$","a+"):
            with self.assertRaises(ValueError):
                validator({"type":"object","properties":{"v":{"pattern":p}}})
    def test_large_catalog_text_results_both_versions(self):
        for version in ("2025-03-26","2026-07-28"):
            self.endpoint["protocol"]=version
            s,f=self.session()
            status,h,_=s.call(f[16000],1);self.assertEqual(status,0)
            status,h,_=s.call(f[16080],h);self.assertEqual(status,0)
            self.assertEqual(s.call(f[16081],h),(0,3,0))
            status,h,_=s.call(f[16002],1);self.assertEqual(status,0)
            status,h,_=s.call(f[16080],h);self.assertEqual(status,0)
            self.assertEqual(s.call(f[16082],h),(0,1,0))
            s.close()
        self.assertEqual(len(self.calls()),4)
        self.assertEqual(self.calls()[1]["arguments"],{"limit":1})
    def test_scope_drift_and_lcd_execute(self):
        s,f=self.session()
        (self.base/"mode").write_text("scope-drift")
        self.assertEqual(s.call(f[16000],1),(ic.FAILED,0,3))
        self.assertEqual(self.calls(),[])
        (self.base/"mode").unlink()
        self.selection={"lcd_sound__sound":{"permission":"read","presets":{"1":{"action":"status","node":"example-node"}}}}
        with self.assertRaises(ValueError):lock(self.endpoint,self.selection)
        self.selection["lcd_sound__sound"]["permission"]="execute"
        s,f=self.session()
        self.assertEqual(s.call(f[16000],1),(ic.DENIED,0,0))
        self.token.write_text("fixture-execute")
        status,h,_=s.call(f[16000],1);self.assertEqual(status,0)
        self.assertEqual([x["arguments"]["action"] for x in self.calls()],["status","status"])
    def test_invalid_preset(self):
        self.selection["agentops__status"]["presets"]["1"]["node"]="bad node"
        with self.assertRaises(ValueError):lock(self.endpoint,self.selection)
        self.assertEqual(self.calls(),[])

if __name__=="__main__":unittest.main()
