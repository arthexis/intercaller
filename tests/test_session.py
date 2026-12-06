import copy
import json
from pathlib import Path
import tempfile
import unittest
from jsonschema import Draft202012Validator
import intercaller as ic
from session_runtime import ResourceTable, Session, MAX_RESOURCES, TTL

ROOT=Path(__file__).resolve().parents[1]

class SessionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name)
        exe=self.base/"agent"
        exe.write_bytes((ROOT/"tests/fixtures/session/agent").read_bytes())
        exe.chmod(0o700)
        self.manifest=json.loads((ROOT/"examples/agentops-session.json").read_text())
        for f in self.manifest["functions"]:
            f["transport"]["executable"]=str(exe)
        path=self.base/"provider.json"
        path.write_text(json.dumps(self.manifest))
        self.functions=ic.registry([path])
        self.policy=self.base/"policy.json"
        self.grants={str(f["label"]):ic.grant_for(f) for f in self.functions}
        self.write_policy()
        self.session=Session(self.functions,self.policy,identity=lambda:"1"*32)
        self.addCleanup(self.session.close)

    def write_policy(self):
        self.policy.write_text(json.dumps({"version":1,"grants":self.grants}))

    def call(self,i,value=1):
        return self.session.call(self.functions[i],value)

    def calls(self):
        p=self.base/"session-calls.jsonl"
        return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []

    def test_lifecycle(self):
        status,h,detail=self.call(0)
        self.assertEqual((status,detail),(0,0))
        self.assertGreater(h,0)
        self.assertEqual(self.call(0),(0,h,0))
        self.assertEqual(self.call(2,h),(0,1,0))
        self.assertEqual(self.call(4,h),(0,1,0))
        self.assertEqual(self.call(4,h),(ic.DENIED,0,0))
        self.assertEqual(self.call(3,h),(0,4,0))
        self.assertEqual(self.call(5,h),(0,1,0))
        self.assertEqual(self.call(2,h),(ic.INVALID,0,0))
        self.assertEqual(self.call(0),(ic.INVALID,0,0))
        self.assertEqual([c[1] for c in self.calls()],["extract","status","cancel","wait"])

    def test_adopt_is_read_only(self):
        _,h,_=self.call(1)
        self.assertEqual(self.call(4,h),(ic.DENIED,0,0))
        self.assertEqual(self.call(2,h),(0,1,0))
        self.assertEqual([c[1] for c in self.calls()],["status","status"])

    def test_ambiguous_submit_never_replays_or_grants_cancel(self):
        (self.base/"session-mode").write_text("ambiguous")
        status,h,detail=self.call(0)
        self.assertEqual((status,detail),(0,4))
        self.assertEqual(self.call(0),(0,h,4))
        self.assertEqual(self.call(2,h),(0,1,0))
        self.assertEqual(self.call(4,h),(ic.DENIED,0,0))
        self.assertEqual([c[1] for c in self.calls()],["extract","status"])

    def test_revocation_and_descriptor_drift(self):
        _,h,_=self.call(0)
        del self.grants["15114"]
        self.write_policy()
        self.assertEqual(self.call(4,h),(ic.DENIED,0,0))
        f=copy.deepcopy(self.functions[2])
        f["transport"]["timeout_ms"]=1
        self.assertEqual(self.session.call(f,h),(ic.INVALID,0,0))
        self.assertEqual(len(self.calls()),1)

    def test_foreign_and_expired(self):
        _,h,_=self.call(0)
        other=Session(self.functions,self.policy)
        self.assertEqual(other.call(self.functions[2],h),(ic.INVALID,0,0))
        self.session.table.entries[h]["expires"]=0
        self.assertEqual(self.call(4,h),(ic.INVALID,0,0))
        self.assertEqual(len(self.calls()),1)

    def test_wait_timeout_retains_handle(self):
        _,h,_=self.call(0)
        (self.base/"session-mode").write_text("timeout")
        f=self.functions[3]
        f["transport"]["timeout_ms"]=100
        self.session.functions[f["label"]]=copy.deepcopy(f)
        self.grants[str(f["label"])]=ic.grant_for(f)
        self.write_policy()
        self.assertEqual(self.call(3,h),(ic.TIMEOUT,0,0))
        self.assertEqual(self.call(2,h),(0,1,0))
        self.assertFalse(any(c[1]=="cancel" for c in self.calls()))

    def test_schema(self):
        schema=json.loads((ROOT/"schemas/provider.schema.json").read_text())
        Draft202012Validator(schema).validate(self.manifest)

    def test_table_caps_type_expiry_no_reuse(self):
        now=[0]
        ids=iter(range(1,100))
        table=ResourceTable(clock=lambda:now[0],token=lambda:next(ids))
        h=table.add("json",{"x":1})
        with self.assertRaises(ValueError):
            table.get(h,"task_receipt")
        table.release(h,"json")
        self.assertNotEqual(h,table.add("json",{}))
        for _ in range(MAX_RESOURCES-1):
            table.add("json",{})
        with self.assertRaises(ValueError):
            table.add("json",{})
        now[0]=TTL
        table.prune()
        self.assertEqual(table.entries,{})
        with self.assertRaises(ValueError):
            table.add("json",{"x":"x"*262145})

if __name__=="__main__":
    unittest.main()
