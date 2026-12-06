import copy
import json
from pathlib import Path
import tempfile
import unittest
from jsonschema import Draft202012Validator
import intercaller as ic
from mcp_stdio import Client, Stdio, lock, validator, ProtocolError
from session_runtime import Session, ResourceTable, MAX_RESOURCES

ROOT=Path(__file__).resolve().parents[1]

class MCPTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name)
        self.endpoint={"argv":["/usr/bin/python3",str(ROOT/"tests/fixtures/mcp_server.py"),str(self.base)],
                       "timeout_ms":3000}
        self.selection={"zeta":{"permission":"execute","presets":{"1":{"value":7}}},
                        "alpha":{"permission":"read","presets":{"1":{"value":4}}}}

    def mode(self,mode):
        (self.base/"mode").write_text(mode)

    def calls(self,method):
        p=self.base/"calls.jsonl"
        return [r for r in (json.loads(x) for x in p.read_text().splitlines()) if r.get("method")==method] if p.exists() else []

    def manifest(self):
        m=lock(self.endpoint,self.selection)
        base={"argument":{"register":":1","min":1,"max":4294967295},"result":":8","permission":"read"}
        m["functions"] += [
            dict(base,name="project",label=4980,transport={"type":"mcp-resource","operation":"uint32",
                "endpoint_sha256":ic.fingerprint(self.endpoint),"pointer":"/structuredContent/value"}),
            dict(base,name="release",label=4981,transport={"type":"mcp-resource","operation":"release"})]
        p=self.base/"lock.json"
        p.write_text(ic.canonical(m))
        return m,ic.registry([p])

    def session(self):
        m,fs=self.manifest()
        self.policy=self.base/"policy.json"
        self.grants={str(f["label"]):ic.grant_for(f) for f in fs}
        self.write_policy()
        s=Session(fs,self.policy)
        self.addCleanup(s.close)
        return s,fs

    def write_policy(self):
        self.policy.write_text(ic.canonical({"version":1,"grants":self.grants}))

    def test_negotiation_and_pagination(self):
        self.mode("downgrade")
        with Stdio(self.endpoint) as t:
            c=Client(t)
            c.initialize()
            self.assertEqual(c.version,"2025-06-18")
            self.assertEqual(set(c.list_tools()),{"alpha","beta","zeta"})
        self.assertEqual(len(self.calls("tools/list")),2)
        self.assertEqual(len(self.calls("notifications/initialized")),1)
        self.assertEqual(self.calls("tools/call"),[])

    def test_modern_stdio(self):
        self.mode("modern")
        self.endpoint["protocol"]="2026-07-28"
        s,fs=self.session()
        status,h,detail=s.call(fs[0],1)
        self.assertEqual((status,detail),(0,0))
        self.assertEqual(s.call(fs[2],h),(0,5,0))
        self.assertEqual(self.calls("initialize"),[])
        self.assertEqual(len(self.calls("server/discover")),2)
        self.assertEqual(len(self.calls("tools/call")),1)

    def test_lock_deterministic_and_append_only(self):
        a=lock(self.endpoint,self.selection)
        self.mode("reverse")
        b=lock(self.endpoint,self.selection)
        self.assertEqual(a,b)
        selection=dict(self.selection,beta={"permission":"read","presets":{"1":{"value":2}}})
        extended=lock(self.endpoint,selection,a)
        labels=lambda m:{f["transport"]["contract"]["name"]:f["label"] for f in m["functions"]}
        self.assertEqual(labels(extended),{"alpha":4900,"zeta":4901,"beta":4902})
        with self.assertRaises(ValueError):
            lock(self.endpoint,{"alpha":self.selection["alpha"]},a)
        self.mode("drift")
        with self.assertRaises(ValueError):
            lock(self.endpoint,self.selection,a)

    def test_legacy_lock_rejected_before_discovery(self):
        old = lock(self.endpoint,self.selection)
        for f in old["functions"]:
            f["label"] += 11100
        before = len(self.calls("tools/list"))
        with self.assertRaises(ValueError):
            lock(self.endpoint,self.selection,old)
        self.assertEqual(len(self.calls("tools/list")),before)
        self.assertEqual(self.calls("tools/call"),[])

    def test_schema_validation_and_unsupported_schema(self):
        selection=copy.deepcopy(self.selection)
        selection["alpha"]["presets"]["1"]["value"]=101
        with self.assertRaises(ValueError):
            lock(self.endpoint,selection)
        for schema in ({"type":"object","$ref":"https://example.invalid/schema"},
                       {"type":"object","properties":{"x":{"pattern":"x+"}}}):
            with self.assertRaises(ValueError):
                validator(schema)
        self.assertEqual(self.calls("tools/call"),[])

    def test_bad_discovery(self):
        for mode in ("duplicate","cursor","version","wrong-id","changed"):
            self.mode(mode)
            with self.subTest(mode=mode),self.assertRaises(ValueError):
                lock(self.endpoint,self.selection)
        self.assertEqual(self.calls("tools/call"),[])

    def test_session_and_grants(self):
        s,fs=self.session()
        status,h,detail=s.call(fs[0],1)
        self.assertEqual((status,detail),(0,0))
        self.assertGreater(h,0)
        self.assertEqual(s.call(fs[2],h),(0,5,0))
        self.assertEqual(s.call(fs[3],h),(0,1,0))
        self.assertEqual(s.call(fs[2],h),(ic.INVALID,0,0))
        self.assertEqual(s.call(fs[0],2),(ic.INVALID,0,0))
        del self.grants["4901"]
        self.write_policy()
        self.assertEqual(s.call(fs[1],1),(ic.DENIED,0,0))
        self.assertEqual(len(self.calls("tools/call")),1)

    def test_drift_blocks_call(self):
        s,fs=self.session()
        self.mode("drift")
        self.assertEqual(s.call(fs[0],1),(ic.FAILED,0,3))
        self.assertEqual(self.calls("tools/call"),[])
        self.assertEqual(s.table.entries,{})

    def test_failure_and_bounds(self):
        s,fs=self.session()
        for mode in ("bad-output","tool-error","rpc-error","oversize"):
            self.mode(mode)
            self.assertEqual(s.call(fs[0],1),(ic.FAILED,0,3))
            self.assertEqual(s.table.entries,{})
        self.mode("timeout")
        self.assertEqual(s.call(fs[0],1),(ic.TIMEOUT,0,0))
        self.assertEqual(s.table.entries,{})
        self.assertEqual(len(self.calls("tools/call")),5)

    def test_resource_cap_and_schema(self):
        m,fs=self.manifest()
        schema=json.loads((ROOT/"schemas/provider.schema.json").read_text())
        Draft202012Validator(schema).validate(m)
        s,fs=self.session()
        for _ in range(MAX_RESOURCES):
            s.table.add("json",{})
        self.assertEqual(s.call(fs[0],1),(ic.INVALID,0,0))
        self.assertEqual(self.calls("tools/call"),[])

if __name__=="__main__":
    unittest.main()
