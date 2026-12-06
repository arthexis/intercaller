import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
import intercaller as ic

ROOT = Path(__file__).resolve().parents[1]

class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.f = ic.registry([ROOT / "providers/demo.json"])[0]
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def call(self, value=42, grants=None):
        return ic.dispatch(self.f, value, {str(self.f["label"]): ic.grant_for(self.f)} if grants is None else grants)

    def cli(self, code, timeout=1000):
        self.f["transport"] = {"type":"cli", "argv":[sys.executable, "-c", code, "{value}"], "timeout_ms":timeout}

    def test_mock(self):
        self.assertEqual(self.call(), (ic.OK,42,0))
        self.assertEqual(self.call(101), (ic.INVALID,0,0))
        self.assertEqual(self.call(True), (ic.INVALID,0,0))

    def test_policy_default_deny_and_drift(self):
        self.assertEqual(self.call(grants={}), (ic.DENIED,0,0))
        old = ic.grant_for(self.f)
        self.f["argument"]["max"] = 101
        self.assertEqual(self.call(grants={"4800":old}), (ic.DENIED,0,0))

    def test_legacy_grants_never_migrate_implicitly(self):
        old = copy.deepcopy(self.f)
        old["label"] = 15800
        self.assertEqual(self.call(grants={"15800": ic.grant_for(old)}), (ic.DENIED,0,0))
        self.assertEqual(self.call(grants={"4800": ic.grant_for(old)}), (ic.DENIED,0,0))

    def test_denied_execute_has_no_effect(self):
        marker = str(Path(self.tmp.name) / "marker")
        self.cli("open(" + repr(marker) + ", 'w').close();print(42)")
        self.f["permission"] = "execute"
        self.assertEqual(self.call(grants={}), (ic.DENIED,0,0))
        self.assertFalse(Path(marker).exists())
        self.assertEqual(self.call(), (ic.OK,42,0))
        self.assertTrue(Path(marker).exists())

    def test_cli_success(self):
        self.cli("import sys; print(int(sys.argv[1])+1)")
        self.assertEqual(self.call(), (ic.OK,43,0))

    def test_cli_failures(self):
        for code, expected in [
            ("print('bad')", (ic.FAILED,0,3)),
            ("print(65536)", (ic.FAILED,0,3)),
            ("raise SystemExit(7)", (ic.FAILED,0,2)),
            ("print('x'*5000)", (ic.FAILED,0,1)),
            ("import sys; sys.stderr.write('x'*5000)", (ic.FAILED,0,1)),
            ("import time; time.sleep(5)", (ic.TIMEOUT,0,0)),
        ]:
            with self.subTest(code=code):
                self.cli(code, 150 if "sleep" in code else 1000)
                self.assertEqual(self.call(), expected)
        self.f["transport"]["argv"][0] = "/nonexistent/intercaller"
        self.assertEqual(self.call(), (ic.UNAVAILABLE,0,0))

    def test_descendant_holding_pipe_times_out(self):
        self.cli("import os,time; child=os.fork(); time.sleep(10) if child==0 else None", 200)
        self.assertEqual(self.call(), (ic.TIMEOUT,0,0))

    def test_invalid_cli(self):
        self.cli("print(42)")
        for argv in [["relative","{value}"], ["/bin/echo","prefix{value}"], ["/bin/echo", "\n"]]:
            self.f["transport"]["argv"] = argv
            self.assertEqual(self.call(), (ic.INVALID,0,0))

    def test_reserved_label(self):
        with self.assertRaises(ValueError):
            ic.registry([ROOT / "providers/demo.json"], reserved=[4800])

    def test_policy_file(self):
        p=Path(self.tmp.name)/"policy.json"
        p.write_text(json.dumps({"version":1,"grants":{"4800":ic.grant_for(self.f)}}))
        self.assertEqual(ic.policy(p)["4800"], ic.grant_for(self.f))
        p.write_text('{"version":1,"grants":{"4800":{},"4800":{}}}')
        with self.assertRaises(ValueError):
            ic.policy(p)

    def test_schema(self):
        from jsonschema import Draft202012Validator
        for name, sample in [
            ("provider", json.loads((ROOT/"providers/demo.json").read_text())),
            ("policy", {"version":1,"grants":{"4800":ic.grant_for(self.f)}})
        ]:
            schema=json.loads((ROOT/"schemas"/(name+".schema.json")).read_text())
            Draft202012Validator.check_schema(schema)
            Draft202012Validator(schema).validate(sample)

if __name__ == "__main__":
    unittest.main()
