import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest
import zipfile
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("intercaller_bundle",ROOT/"packaging/bundle.py")
bundle=importlib.util.module_from_spec(spec)
spec.loader.exec_module(bundle)

class BundleTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name)
        self.archive=self.base/"one.zip"
        self.sha=bundle.build(ROOT,self.archive)["sha256"]

    def test_determinism_and_allowlist(self):
        other=self.base/"two.zip"
        self.assertEqual(bundle.build(ROOT,other)["sha256"],self.sha)
        self.assertEqual(other.read_bytes(),self.archive.read_bytes())
        contents=bundle.read_bundle(self.archive,self.sha)
        self.assertNotIn("policy.json",contents)
        self.assertNotIn("tests/native.sh",contents)
        self.assertIn("native_bridge.h",contents)
        self.assertIn("native_session.h",contents)
        with self.assertRaises(FileExistsError):bundle.build(ROOT,other)

    def test_external_digest_and_archive_members(self):
        with self.assertRaises(ValueError):bundle.read_bundle(self.archive,"0"*64)
        with zipfile.ZipFile(self.archive,"a") as z:z.writestr("../outside","bad")
        sha=hashlib.sha256(self.archive.read_bytes()).hexdigest()
        with self.assertRaises(ValueError):bundle.read_bundle(self.archive,sha)

    @patch.object(bundle,"dependencies",return_value="/mock/ick")
    @patch.object(bundle,"smoke")
    def test_install_noop_and_tamper(self,smoke,deps):
        prefix=self.base/"prefix"
        self.assertTrue(bundle.install(self.archive,self.sha,prefix)["changed"])
        self.assertFalse(bundle.install(self.archive,self.sha,prefix)["changed"])
        smoke.assert_called_once()
        (prefix/"current/intercaller.py").write_text("tampered")
        with self.assertRaises(ValueError):bundle.install(self.archive,self.sha,prefix)

    @patch.object(bundle,"dependencies",return_value="/mock/ick")
    @patch.object(bundle,"smoke",side_effect=ValueError("compiler failed"))
    def test_failed_smoke_never_activates(self,smoke,deps):
        prefix=self.base/"prefix"
        with self.assertRaises(ValueError):bundle.install(self.archive,self.sha,prefix)
        self.assertFalse((prefix/"current").exists())
        self.assertEqual(list((prefix/"releases").iterdir()),[])

    @patch.object(bundle,"dependencies",side_effect=ValueError("dependency missing"))
    def test_missing_dependency_precedes_prefix(self,deps):
        prefix=self.base/"prefix"
        with self.assertRaises(ValueError):bundle.install(self.archive,self.sha,prefix)
        self.assertFalse(prefix.exists())

    @patch.object(bundle,"dependencies",return_value="/mock/ick")
    def test_unmanaged_pointer_and_prefix(self,deps):
        prefix=self.base/"prefix";prefix.mkdir()
        (prefix/"current").symlink_to("/tmp")
        with self.assertRaises(ValueError):bundle.install(self.archive,self.sha,prefix)
        alias=self.base/"alias";alias.symlink_to(prefix)
        with self.assertRaises(ValueError):bundle.install(self.archive,self.sha,alias)

if __name__=="__main__":unittest.main()
