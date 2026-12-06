import copy
import json
from pathlib import Path
import tempfile
import unittest
import intercaller

DEMO = Path(__file__).resolve().parents[1] / "providers/demo.json"

class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(DEMO.read_text())
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "manifest.json"

    def check(self, data):
        self.path.write_text(json.dumps(data))
        return intercaller.registry([self.path])

    def test_deterministic(self):
        f = self.check(self.data)
        self.assertEqual(intercaller.generate(f), intercaller.generate(intercaller.registry([DEMO])))
        self.assertIn("ick_linelabel(4800);", intercaller.generate(f))

    def test_invalid(self):
        for key, value in [("label", 1000), ("label", 5000), ("label", True), ("permission", "execute"),
                           ("result", ".9"), ("name", "x;foo"),
                           ("transport", {"type": "cli", "operation": "identity"}),
                           ("argument", {"register":".1", "min":0, "max":65536})]:
            with self.subTest(key=key, value=value):
                obj = copy.deepcopy(self.data)
                obj["functions"][0][key] = value
                with self.assertRaises(ValueError):
                    self.check(obj)

    def test_namespace_and_legacy_rejection(self):
        low, high = intercaller.EXTENSION_RANGE
        allocated = set()
        for start, end in intercaller.RANGES.values():
            self.assertTrue(low <= start <= end <= high)
            labels = set(range(start, end + 1))
            self.assertFalse(allocated & labels)
            allocated |= labels
        self.assertEqual(intercaller.MCP_TOOL_RANGE, (4900, 4979))
        self.assertEqual(intercaller.MCP_RESOURCE_RANGE, (4980, 4999))
        for legacy in (15800, 4500, 4999):
            obj = copy.deepcopy(self.data)
            obj["functions"][0]["label"] = legacy
            with self.assertRaises(ValueError):
                self.check(obj)

    def test_duplicate_labels(self):
        obj = copy.deepcopy(self.data)
        f = copy.deepcopy(obj["functions"][0])
        f["name"] = "other"
        obj["functions"].append(f)
        with self.assertRaises(ValueError):
            self.check(obj)

    def test_duplicate_providers(self):
        with self.assertRaises(ValueError):
            intercaller.registry([DEMO, DEMO])

    def test_duplicate_json_keys(self):
        self.path.write_text('{"version":1,"version":1}')
        with self.assertRaises(ValueError):
            intercaller.load(self.path)

if __name__ == "__main__":
    unittest.main()
