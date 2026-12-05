import copy
import json
from pathlib import Path
import tempfile
import unittest
from jsonschema import Draft202012Validator
import intercaller as ic

ROOT = Path(__file__).resolve().parents[1]

class AgentOpsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.exe = self.base/"agent"
        self.exe.write_bytes((ROOT/"tests/fixtures/agent").read_bytes())
        self.exe.chmod(0o700)
        self.manifest = json.loads((ROOT/"providers/agentops.json").read_text())
        self.manifest["functions"] += json.loads((ROOT/"examples/agentops-task-presets.json").read_text())["functions"]
        for f in self.manifest["functions"]:
            f["transport"]["executable"] = str(self.exe)
        p = self.base/"provider.json"
        p.write_text(json.dumps(self.manifest))
        self.functions = ic.registry([p])
        self.grants = {str(f["label"]):ic.grant_for(f) for f in self.functions}

    def mode(self, mode):
        (self.base/"agent-mode").write_text(mode)

    def calls(self):
        p=self.base/"agent-calls.jsonl"
        return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []

    def call(self,index,value=None,grants=None):
        f=self.functions[index]
        return ic.dispatch(f,f["argument"]["min"] if value is None else value,
                           self.grants if grants is None else grants)

    def test_admission_projections(self):
        self.assertEqual([self.call(i) for i in range(4)],[(0,n,0) for n in (1,1,3,2)])
        self.assertEqual(self.calls(),[["status","--json"]]*4)
        self.mode("unavailable")
        self.assertEqual(self.call(0),(0,0,0))
        self.assertEqual(self.call(3),(0,2,0)) # nominal free is not permission

    def test_missing_admission(self):
        self.mode("unknown")
        self.assertEqual(self.call(0),(ic.FAILED,0,3))

    def test_task_states(self):
        for state,number in (("queued",1),("succeeded",2),("failed",3),("cancelled",4)):
            self.mode(state)
            self.assertEqual(self.call(4),(0,number,0))
            if state != "queued":
                self.assertEqual(self.call(5),(0,number,0))
        self.assertTrue(all(c[0]=="task" and c[1] in ("status","wait") and c[2]=="0"*32 for c in self.calls()))

    def test_wait_nonterminal_and_wrong_identity(self):
        self.mode("queued")
        self.assertEqual(self.call(5),(ic.FAILED,0,3))
        self.mode("wrong-id")
        self.assertEqual(self.call(4),(ic.FAILED,0,3))

    def test_bounded_wait(self):
        self.mode("timeout")
        f=self.functions[5]
        f["transport"]["timeout_ms"]=100
        self.grants[str(f["label"])]=ic.grant_for(f)
        self.assertEqual(self.call(5),(ic.TIMEOUT,0,0))
        self.assertLessEqual(len(self.calls()),1)
        self.assertTrue(all(c[:2]==["task","wait"] for c in self.calls()))

    def test_deny_and_invalid(self):
        self.assertEqual(self.call(0,grants={}),(ic.DENIED,0,0))
        self.assertEqual(self.call(0,1),(ic.INVALID,0,0))
        self.assertEqual(self.call(4,2),(ic.INVALID,0,0))
        self.functions[4]["transport"]["tasks"]["1"]="a"*32
        self.assertEqual(self.call(4),(ic.DENIED,0,0))
        self.assertEqual(self.calls(),[])

    def test_disallowed_operations(self):
        for key,value in (("operation","task_cancel"),("executable","/bin/sh"),("tasks",{"1":"--help"})):
            f=copy.deepcopy(self.functions[4])
            f["transport"][key]=value
            self.assertEqual(ic.dispatch(f,1,{str(f["label"]):ic.grant_for(f)}),(ic.INVALID,0,0))
        self.assertEqual(self.calls(),[])

    def test_schema(self):
        schema=json.loads((ROOT/"schemas/provider.schema.json").read_text())
        Draft202012Validator.check_schema(schema)
        v=Draft202012Validator(schema)
        v.validate(self.manifest)
        self.manifest["functions"][0]["permission"]="execute"
        self.assertFalse(v.is_valid(self.manifest))

    def test_malformed_receipt(self):
        raw=json.dumps({"schema_version":1,"command":"task status","status":"error",
                        "data":{"task_id":"a"*32,"state":"failed"},"error":None}).encode()
        self.assertEqual(ic.agentops_result(raw,1,"task status",task_id="a"*32),(0,3,0))
        self.assertEqual(ic.agentops_result(raw,0,"task status",task_id="a"*32),(ic.FAILED,0,3))
        self.assertEqual(ic.agentops_result(raw,1,"task wait",task_id="a"*32),(ic.FAILED,0,3))

if __name__=="__main__":
    unittest.main()
