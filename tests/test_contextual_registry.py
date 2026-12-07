import copy
import json
import tempfile
import unittest
from pathlib import Path

import contextual_registry as registry


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.data = registry.load()

    def invalid(self, change):
        data = copy.deepcopy(self.data)
        change(data)
        with self.assertRaises(ValueError):
            registry.validate(data)

    def test_allocations_and_occupied_labels(self):
        self.assertEqual(self.data["initializer_label"], 4200)
        for label in (4200, 4290):
            with self.assertRaises(ValueError):
                registry.validate(self.data, [label])
        for label in (4000, 4100, 4800, 4900, 5000, True):
            self.invalid(lambda d: d.update(initializer_label=label))
        self.invalid(lambda d: d["test_labels"].append(4200))

    def test_typed_ids_and_symbols(self):
        self.assertEqual(self.data["namespaces"]["domain"][0]["id"],
                         self.data["namespaces"]["channel"][0]["id"])
        self.invalid(lambda d: d["namespaces"]["domain"][1].update(id=1))
        self.invalid(lambda d: d["namespaces"]["domain"][0].update(id=True))
        for symbol in ("DO", "lcd", "L-CD", "LCD"):
            self.invalid(lambda d: d["namespaces"]["domain"][0].update(symbol=symbol))

    def test_deterministic_canonical_serialization(self):
        reordered = copy.deepcopy(self.data)
        reordered["test_labels"].reverse()
        for entries in reordered["namespaces"].values():
            entries.reverse()
        self.assertEqual(registry.canonical(self.data), registry.canonical(reordered))
        self.assertEqual(json.loads(registry.canonical(self.data)), self.data)

    def test_duplicate_json_keys_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "registry.json"
            path.write_text('{"version": 1, "version": 1}', encoding="ascii")
            with self.assertRaises(ValueError):
                registry.load(path)


if __name__ == "__main__":
    unittest.main()
