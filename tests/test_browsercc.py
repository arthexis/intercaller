"""Synthetic package fixtures only. No network, SDK or real binaries."""
import hashlib
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from wasm import stage_browsercc as cc


def sha(data):
    return hashlib.sha256(data).hexdigest()


def package(change=None):
    files = {"dist/" + n: n.encode() for n in cc.DIST | {"index.d.ts"}}
    manifest = {k: {"bytes": len(v), "sha256": sha(v)} for k, v in files.items()}
    files.update({n: b"receipt" for n in cc.EVIDENCE})
    files["package.json"] = b'{"name":"@arthexis/browsercc","version":"0.1.1-arthexis.1"}'
    files["PROVENANCE.json"] = json.dumps({"files": manifest}).encode()
    files["notices/llvm.txt"] = b"notice"
    if change:
        files.update(change)
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w:gz") as archive:
        for name, data in files.items():
            entry = tarfile.TarInfo("package/" + name)
            entry.size = len(data)
            archive.addfile(entry, io.BytesIO(data))
    return output.getvalue()


class BrowserCC(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.archive = self.root / "candidate"
        self.site = self.root / "site"
        self.receipt = self.root / "receipt"

    def stage(self):
        cc.stage(self.archive, self.site, self.receipt)

    def test_private_zip(self):
        raw = package()
        with zipfile.ZipFile(self.archive, "w") as z:
            z.writestr(cc.MEMBER, raw)
            z.writestr("intercal-source/old.tar.gz", b"obsolete")
        with patch.object(cc, "ZIP_SHA256", sha(self.archive.read_bytes())), \
                patch.object(cc, "PACKAGE_SHA256", sha(raw)):
            self.stage()
        vendor = self.site / "vendor/browsercc"
        self.assertEqual({p.name for p in vendor.iterdir()}, cc.DIST)
        self.assertEqual((vendor / "index.js").read_bytes(), b"index.js")
        self.assertEqual((self.site / "notices/browsercc/llvm.txt").read_bytes(), b"notice")
        self.assertTrue((self.receipt / "browsercc-source.tar.gz").exists())
        self.assertFalse(list(self.root.rglob("old.tar.gz")))

    def test_untrusted_input(self):
        with self.assertRaises(FileNotFoundError):
            self.stage()
        self.archive.write_bytes(package())
        with self.assertRaisesRegex(ValueError, "reviewed"):
            self.stage()
        self.assertFalse(self.site.exists())

    def test_package_checks(self):
        for change in ({"dist/index.js": b"modified"}, {"dist/extra": b"x"},
                       {"package.json": b'{"name":"browsercc"}'}, {"../escape": b"x"}):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as tmp:
                raw = package(change)
                self.archive.write_bytes(raw)
                with patch.object(cc, "PACKAGE_SHA256", sha(raw)), self.assertRaises(ValueError):
                    cc.stage(self.archive, Path(tmp)/"site", Path(tmp)/"receipt")
        self.assertFalse((self.root / "escape").exists())
