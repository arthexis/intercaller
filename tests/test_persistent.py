import copy
import json
from pathlib import Path
import tempfile
import unittest
import intercaller as ic
from session_runtime import Session

ROOT = Path(__file__).resolve().parents[1]

class PersistentTests(unittest.TestCase):
    def test_live_policy_and_exact_registry(self):
        with tempfile.TemporaryDirectory() as tmp:
            policy = Path(tmp)/"policy.json"
            functions = ic.registry([ROOT/"providers/demo.json"])
            f = functions[0]
            def grant(enabled):
                policy.write_text(json.dumps({"version":1,"grants":
                    {str(f["label"]):ic.grant_for(f)} if enabled else {}}))
            grant(True)
            session = Session(functions,policy)
            try:
                self.assertEqual(session.call(f,42),(ic.INVALID,0,0))
                self.assertEqual(session.call(f,42,persistent=True),(ic.OK,42,0))
                self.assertIsNone(session.mcp_pool)
                self.assertEqual(session.call(f,101,persistent=True),(ic.INVALID,0,0))
                changed = copy.deepcopy(f)
                changed["argument"]["max"] = 101
                self.assertEqual(session.call(changed,42,persistent=True),(ic.INVALID,0,0))
                grant(False)
                self.assertEqual(session.call(f,42,persistent=True),(ic.DENIED,0,0))
                policy.write_text("not JSON")
                self.assertEqual(session.call(f,42,persistent=True),(ic.DENIED,0,0))
                grant(True)
                self.assertEqual(session.call(f,42,persistent=True),(ic.OK,42,0))
                self.assertIsNone(session.mcp_pool)
            finally:
                session.close()
