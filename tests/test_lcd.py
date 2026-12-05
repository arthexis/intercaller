import copy
import json
from pathlib import Path
import tempfile
import unittest
from jsonschema import Draft202012Validator
import intercaller as ic

ROOT = Path(__file__).resolve().parents[1]

class LCDTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.exe = self.base / "gway-lcd-sound"
        self.exe.write_bytes((ROOT/"tests/fixtures/gway-lcd-sound").read_bytes())
        self.exe.chmod(0o700)
        self.manifest = json.loads((ROOT/"providers/lcd-sound.json").read_text())
        for f in self.manifest["functions"]:
            f["transport"]["executable"] = str(self.exe)
        self.path = self.base/"lcd.json"
        self.path.write_text(json.dumps(self.manifest))
        self.functions = ic.registry([self.path])
        self.grants = {str(f["label"]):ic.grant_for(f) for f in self.functions}

    def call(self, index, value=1, grants=None):
        return ic.dispatch(self.functions[index],value,self.grants if grants is None else grants)

    def calls(self):
        p=self.base/"calls.jsonl"
        return [json.loads(line) for line in p.read_text().splitlines()] if p.exists() else []

    def test_named(self):
        self.assertEqual(self.call(0), (ic.OK,1,0))
        self.assertEqual(self.calls(), [["sound","play","ok"]])

    def test_publish(self):
        self.assertEqual(self.call(1), (ic.OK,1,0))
        args=self.calls()[0]
        self.assertEqual(args[:3],["lcd","interactive","publish"])
        self.assertEqual(json.loads(args[3]),{"message_id":"intercaller:ready","lines":["INTERCALLER","READY"],"ttl_seconds":15,"priority":"normal","dismissible":True})

    def test_sequence(self):
        self.assertEqual(self.call(2), (ic.OK,1,0))
        args=self.calls()[0]
        self.assertEqual(args[:3],["sound","play","--sequence"])
        self.assertEqual(json.loads(args[3]),{"format":"gway-piano-v1","notes":[[440,.12,.03],[660,.12,0]]})

    def test_denied_invalid_and_drift_no_effect(self):
        self.assertEqual(self.call(0, grants={}), (ic.DENIED,0,0))
        self.assertEqual(self.call(0, 99), (ic.INVALID,0,0))
        self.functions[0]["transport"]["presets"]["1"]="warning"
        self.assertEqual(self.call(0), (ic.DENIED,0,0))
        self.assertEqual(self.calls(), [])

    def test_rejection(self):
        (self.base/"reject").touch()
        self.assertEqual(self.call(1), (ic.FAILED,0,2))
        self.assertEqual(len(self.calls()),1)

    def test_invalid_definitions(self):
        for index, key, bad in [(0,"presets",{"1":"--unmute"}),(0,"executable","/bin/bash"),
                                (1,"presets",{"1":{"message_id":"foreign","lines":["a","b"],"ttl_seconds":15}}),
                                (2,"presets",{"1":[[440,400,400]]*12}),
                                (2,"presets",{"1":[[True,120,0]]})]:
            with self.subTest(index=index,key=key):
                f=copy.deepcopy(self.functions[index])
                f["transport"][key]=bad
                self.assertEqual(ic.dispatch(f,1,{str(f["label"]):ic.grant_for(f)}),(ic.INVALID,0,0))
        self.assertEqual(self.calls(),[])

    def test_schema(self):
        schema=json.loads((ROOT/"schemas/provider.schema.json").read_text())
        Draft202012Validator(schema).validate(self.manifest)
        f=copy.deepcopy(self.manifest)
        f["functions"][0]["permission"]="read"
        self.assertFalse(Draft202012Validator(schema).is_valid(f))

    def test_environment(self):
        env=ic.lcd_environment(str(self.exe))
        self.assertNotIn("GWAY_LCD_SOUND_FORCE_LOCAL",env)
        self.assertEqual(env["PATH"].split(":")[0],str(self.base))
        self.assertTrue(env["HOME"].startswith("/"))

if __name__=="__main__":
    unittest.main()
