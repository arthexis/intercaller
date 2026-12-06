import json
from pathlib import Path
import tempfile
import unittest
import compiler_autoload as a
import intercaller as ic

DEMO = Path(__file__).resolve().parents[1] / "examples/ide"

class ResolverTests(unittest.TestCase):
    def setUp(self):
        self.functions, self.grants = a.synthetic_registry(
            DEMO/"identity.json", DEMO/"identity-lock.json", DEMO/"identity-policy.json")
        self.regs = {1, 8, 9, 10}

    def select(self, definitions=(), calls=(), reverse=(), regs=None, grants=None):
        return a.resolve(set(definitions), set(calls), set(reverse), self.regs if regs is None else regs,
                         self.functions, self.grants if grants is None else grants)

    def test_selection(self):
        self.assertEqual(self.select(calls=[4800, 4800]), [a.IDENTITY])
        self.assertEqual(self.select(definitions=[4800], calls=[4800]), [])
        self.assertEqual(self.select(calls=[1000]), [])
        self.assertEqual(self.select(), [])
        for calls in ([4801], [4000], [4999], [4800, 2000]):
            with self.assertRaises(ValueError):
                self.select(calls=calls)
        with self.assertRaisesRegex(ValueError, "reverse"):
            self.select(calls=[4800], reverse=[4800])

    def test_authority(self):
        for grants in ({}, {"4800":{"sha256":"0"*64,"permission":"read"}}):
            with self.assertRaisesRegex(ValueError, "grant"):
                self.select(calls=[4800], grants=grants)
        with self.assertRaisesRegex(ValueError, "registers"):
            self.select(calls=[4800], regs={1,8})
        with tempfile.TemporaryDirectory() as tmp:
            lock = Path(tmp)/"lock.json"
            lock.write_text(json.dumps({"version":1,"labels":{"4800":"0"*64}}))
            with self.assertRaisesRegex(ValueError, "lock"):
                a.synthetic_registry(DEMO/"identity.json", lock, DEMO/"identity-policy.json")
            manifest = Path(tmp)/"manifest.json"
            obj = ic.read_json(DEMO/"identity.json")
            obj["functions"][0]["argument"]["max"] = 99
            manifest.write_text(json.dumps(obj))
            with self.assertRaisesRegex(ValueError, "descriptor"):
                a.synthetic_registry(manifest, DEMO/"identity-lock.json", DEMO/"identity-policy.json")

    def test_native_metadata(self):
        obj = {"version":1,"definitions":[4803],"next":[4800],
               "other_targets":[],"onespots":[1],"twospots":[]}
        self.assertEqual(a.parse_metadata(json.dumps(obj)), ({4803},{4800},set(),{1}))
        for key, value in (("version",2),("version",True),("next",[4800,4800]),
                           ("next",[4801,4800]),("next",[True]),("next",[65536]),
                           ("definitions","4803"),("twospots",[-1])):
            with self.assertRaises(ValueError):
                a.parse_metadata(json.dumps(dict(obj, **{key:value})))
        with self.assertRaises(ValueError):
            a.parse_metadata('{"version":1,"version":1}')
        self.assertFalse(a.needs_probe("DO .1 <- #4800"))
        self.assertTrue(a.needs_probe("(4 8 0 0)"))

    def test_specialized_identity(self):
        text = a.native_identity_source(self.functions, self.grants)
        self.assertIn("ick_linelabel(4800)",text)
        self.assertNotIn("ic_call",text)
        with self.assertRaises(ValueError):
            a.native_identity_source(self.functions,{})

if __name__ == "__main__":
    unittest.main()
