from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from wasm import changes, delivery, source_bundle


class Delivery(unittest.TestCase):
    def test_dates_and_pin(self):
        changes.check_pin((delivery.ROOT / "wasm/compiler-revision").read_text().strip())
        with self.assertRaises(ValueError):
            changes.check_pin("unknown")
        data = b"#define FLAG 1\n"
        for name in changes.BOTH | changes.FIRST:
            tagged = changes.marked(name, data)
            self.assertTrue(tagged.endswith(data))
            self.assertIn(b"2026-12-05", tagged)
            self.assertEqual(name in changes.BOTH, b"2026-12-06" in tagged)
            if name.startswith("src/"):
                self.assertEqual(data.count(b"\n"), tagged.count(b"\n"))
        self.assertEqual(changes.marked("COPYING", data), data)

    def test_pair_includes_source_and_excludes_unrelated_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for path in ("site.sha256", delivery.BOM, "private.txt"):
                (base / path).write_bytes(b"receipt")
            source_bundle.write_bundle(base / delivery.SOURCE,
                [(n, b"receipt", False) for n in ("site.sha256", delivery.BOM)],
                {"intercaller": "a" * 40})
            with patch.object(source_bundle, "check_receipts"), patch.object(
                    delivery, "site_files", return_value=[("index.html", b"site")]):
                delivery.pair(base, base)
                with ZipFile(next(base.glob("*.zip"))) as archive:
                    self.assertEqual(set(archive.namelist()),
                        {"index.html", "site/index.html", delivery.SOURCE, "SHA256SUMS"})
                    self.assertEqual(archive.read(delivery.SOURCE), (base / delivery.SOURCE).read_bytes())
                    self.assertIn(delivery.SOURCE.encode(), archive.read("index.html"))
                    self.assertIn(delivery.sha(b"site").encode(), archive.read("SHA256SUMS"))
                (base / delivery.BOM).write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError, "source receipt mismatch"):
                    delivery.pair(base, base)

    def test_changed_payload_fails_before_packing(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "site.sha256").write_text("0" * 64 + "  ./index.html\n")
            (base / delivery.BOM).write_bytes(b"test")
            (base / "index.html").write_text("changed")
            with patch.object(delivery, "check_receipts"), patch.object(delivery, "inventory"):
                with self.assertRaisesRegex(ValueError, "site receipt mismatch"):
                    list(delivery.site_files(base, base, "a" * 40))
