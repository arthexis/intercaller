"""Release contracts use no credentials or network."""
import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile

from ci import wasm_release as gate


class ReleaseTests(unittest.TestCase):
    def test_manifest_is_frozen(self):
        lines = "".join(f"{sha}  {name}\n" for name, (_, sha) in gate.FILES.items()
                        if name != "SHA256SUMS").encode()
        self.assertEqual((len(lines), hashlib.sha256(lines).hexdigest()), gate.FILES["SHA256SUMS"])
        self.assertEqual(sum(s for s, _ in gate.FILES.values()), 48675161)

    def test_handoff_checks_names_sizes_and_content(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for i, extra in enumerate((True, False)):
                with zipfile.ZipFile(root / "bundle", "w", zipfile.ZIP_DEFLATED) as z:
                    for name, (size, _) in gate.FILES.items():
                        z.writestr(name, bytes(size) if not extra else b"x")
                    if extra:
                        z.writestr("../escape", b"unexpected")
                with self.assertRaisesRegex(ValueError, "Transport" if extra else "Audit mismatch"):
                    gate.receive(root / "bundle", root / str(i))
                self.assertFalse((root / "escape").exists())

    @patch.object(gate, "verify")
    @patch.object(gate.subprocess, "run")
    @patch.object(gate, "api")
    def test_publication_requires_dispatch_and_verified_draft(self, api, run, verify):
        env = dict(GITHUB_REPOSITORY=gate.REPO, GITHUB_REF="refs/heads/main",
                   GITHUB_SHA="a" * 40, GITHUB_EVENT_NAME="workflow_dispatch",
                   CONFIRM_TAG=gate.TAG)
        with patch.dict(os.environ, env, clear=True):
            for key in ("GITHUB_REPOSITORY", "GITHUB_REF", "GITHUB_EVENT_NAME", "CONFIRM_TAG"):
                with patch.dict(os.environ, {key: "wrong"}), self.assertRaises(ValueError):
                    gate.publish(Path("offer"))
            api.assert_not_called()
            run.assert_not_called()
            assets = [dict(name=n, state="uploaded", digest="sha256:" + sha, size=size)
                      for n, (size, sha) in gate.FILES.items()]
            draft = dict(id=9, tag_name=gate.TAG, target_commitish=gate.REV,
                         draft=True, assets=assets)
            prefix = [dict(sha=env["GITHUB_SHA"]), dict(sha=gate.REV), [], [], [draft]]
            for change in (dict(target_commitish="main"), dict(assets=assets[:-1]),
                           dict(assets=[dict(a, digest="sha256:wrong") for a in assets])):
                api.side_effect = prefix + [dict(draft, **change)]
                with self.assertRaises(ValueError):
                    gate.publish(Path("offer"))
                self.assertFalse(any(len(c.args) > 1 for c in api.call_args_list))
            api.side_effect = prefix + [draft, [], dict(draft=False, tag_name=gate.TAG, html_url="test")]
            gate.publish(Path("offer"))
            api.assert_called_with("releases/9", {"draft": False})
            self.assertIn("--draft", run.call_args.args[0])

    def test_workflow_is_manual_and_segregates_write(self):
        workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/wasm-release.yml").read_text()
        self.assertIn("on:\n  workflow_dispatch:", workflow)
        self.assertNotIn("pull_request", workflow)
        self.assertNotIn("push:", workflow)
        self.assertIn("default: verify", workflow)
        self.assertIn("inputs.confirm_tag == '" + gate.TAG + "'", workflow)
        self.assertEqual(workflow.count("contents: write"), 1)
        build, release = workflow.split("\n  publish:\n")
        self.assertNotIn("contents: write", build)
        self.assertIn("needs: rebuild", release)
        self.assertNotIn("GH_TOKEN", release.split("\n  verify-public:\n")[1])
        self.assertNotIn("secrets.", workflow)
