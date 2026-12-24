"""Offline lifecycle tests with disposable inputs and real signals."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from ci import workspace as ws


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.env = dict(os.environ, RUNNER_TEMP=str(self.base))
        self.root = self.base / f"intercaller-build-{os.getuid()}"
        self.cli = [sys.executable, ws.__file__]
        self.out = self.base / "release"

    def job(self, code, *args, expected=0):
        p = subprocess.run([*self.cli, *args, "--", sys.executable, "-c", code],
                           env=self.env, capture_output=True, text=True, timeout=15)
        self.assertEqual(p.returncode, expected, p.stderr)
        return p

    def test_export_and_peak(self):
        p = self.job('''import os, pathlib
temp = pathlib.Path(os.environ["TMPDIR"])
for key in ("HOME", "npm_config_cache", "XDG_CACHE_HOME", "EM_CACHE"):
    assert pathlib.Path(os.environ[key]).is_relative_to(temp)
(temp/"sdk").write_bytes(b"x"*1048576)
result = pathlib.Path(os.environ["INTERCALLER_RESULT"])
(result/"ick").write_bytes(b"verified")
(result/"ick").chmod(0o755)
(result/"LICENSE").write_text("terms")
''', "--output", self.out)
        stats = json.loads(p.stderr)
        self.assertGreaterEqual(stats["peak_sampled_bytes"], 1048576)
        self.assertEqual(stats["remaining_bytes"], 0)
        self.assertFalse(list(self.root.iterdir()))
        self.assertEqual((self.out/"ick").read_bytes(), b"verified")
        self.assertTrue(os.access(self.out/"ick", os.X_OK))
        self.assertEqual((self.out/"LICENSE").read_text(), "terms")
        self.assertIn(hashlib.sha256(b"verified").hexdigest(), (self.out/"SHA256SUMS").read_text())
        self.assertFalse((self.out/"sdk").exists())
        self.job("pass", "--output", self.out, expected=1)
        self.assertEqual((self.out/"ick").read_bytes(), b"verified")

    def test_failure_and_retention(self):
        fail = 'import tempfile; tempfile.mkdtemp(); raise SystemExit(7)'
        p = self.job(fail, "--output", self.out, expected=7)
        self.assertEqual(json.loads(p.stderr)["remaining_bytes"], 0)
        self.assertFalse(self.out.exists())
        self.job(fail, "--keep", expected=7)
        retained, = self.root.iterdir()
        ws.collect(self.root)
        self.assertTrue(retained.exists())
        ws.collect(self.root, budget=0)
        self.assertFalse(retained.exists())
        self.job("pass", "--keep")
        ws.collect(self.root, age=0)
        self.assertFalse(list(self.root.iterdir()))

    def test_lock_and_cancel(self):
        with subprocess.Popen([*self.cli, "--", sys.executable, "-c",
                               'import os,time; print(os.environ["TMPDIR"],flush=True); time.sleep(30)'],
                              env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True) as proc:
            try:
                active = Path(proc.stdout.readline().strip())
                self.assertEqual(active.parent, self.root)
                ws.collect(self.root, age=0, budget=0)
                self.assertTrue((active/".owner").exists())
                self.job("pass")
                self.assertTrue(active.exists())
            finally:
                proc.terminate()
                _, err = proc.communicate(timeout=5)
            self.assertEqual(proc.returncode, 143, err)
            self.assertEqual(json.loads(err)["remaining_bytes"], 0)
            self.assertFalse(active.exists())

    def test_foreign_paths_and_links(self):
        user = self.base/"repo"
        user.mkdir()
        (user/"local").write_text("uncommitted")
        self.root.symlink_to(user)
        self.job("pass", expected=1)
        self.root.unlink()
        self.job('import os; os.symlink(%r, os.environ["TMPDIR"]+"/link")' % str(user))
        (self.root/("job-"+"0"*32)).symlink_to(user)
        fake = self.root/("job-"+"1"*32)
        fake.mkdir(mode=0o700)
        (fake/".owner").write_text("not owned")
        ws.collect(self.root, age=0)
        self.assertTrue(fake.exists())
        self.job('import os; os.symlink(%r, os.environ["INTERCALLER_RESULT"]+"/link")'
                 % str(user), "--output", self.out, expected=1)
        self.assertFalse(self.out.exists())
        self.assertEqual((user/"local").read_text(), "uncommitted")

    def test_checkout_and_replaced_marker(self):
        self.job('import os; os.mkdir(os.environ["TMPDIR"]+"/.git")', expected=1)
        job, = self.root.iterdir()
        ws.collect(self.root, age=0)
        self.assertTrue((job/".git").exists())
        (job/".git").rmdir()
        (job/".owner").unlink()
        (job/".owner").symlink_to(self.base/"missing")
        ws.collect(self.root, age=0)
        self.assertTrue(job.exists())

    def test_bad_copy_has_no_receipt(self):
        stage = self.base/"stage"
        stage.mkdir(mode=0o700)
        (stage/"file").write_text("source")
        with patch.object(ws.shutil, "copyfileobj", return_value=None):
            with self.assertRaisesRegex(ValueError, "verification failed"):
                ws.export(stage, self.out)
        self.assertFalse((self.out/"SHA256SUMS").exists())
