from pathlib import Path
import tempfile
import unittest
from credential_store import store
from mcp_http import credential

class CredentialTests(unittest.TestCase):
    def test_private_atomic_store_and_rotation(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"bearer"
            store(p,"fixture-first")
            self.assertEqual(credential(str(p)),"fixture-first")
            self.assertEqual(p.stat().st_mode & 0o777,0o600)
            with self.assertRaises(FileExistsError):store(p,"fixture-second")
            self.assertEqual(credential(str(p)),"fixture-first")
            store(p,"fixture-second",replace=True)
            self.assertEqual(credential(str(p)),"fixture-second")
            self.assertEqual(list(Path(d).iterdir()),[p])
    def test_unsafe_destinations(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);p=root/"token";target=root/"target"
            target.write_text("unchanged");p.symlink_to(target)
            with self.assertRaises(ValueError):store(p,"fixture-token",replace=True)
            self.assertEqual(target.read_text(),"unchanged")
            root.chmod(0o755)
            with self.assertRaises(ValueError):store(root/"other","fixture-token")
            root.chmod(0o700)
            with self.assertRaises(ValueError):store(root/"other","not valid")
            self.assertFalse((root/"other").exists())

if __name__=="__main__":unittest.main()
