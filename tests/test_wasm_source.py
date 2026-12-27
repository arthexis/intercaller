import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from wasm import source_bundle as bundle


class Recovery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.inputs = [("folder/source.c", b"input", False), ("run", b"run", True)]
        self.meta = {"intercaller": "a" * 40}
        site, sbom = self.receipts()
        self.inputs.extend([("site.sha256", site, False), (bundle.BOM, sbom, False)])


    def test_repeatable_and_exclusive(self):
        a, b = self.base / "a", self.base / "b"
        for path in (a, b):
            bundle.write_bundle(path, self.inputs, self.meta)
        self.assertEqual(a.read_bytes(), b.read_bytes())
        with self.assertRaises(FileExistsError):
            bundle.write_bundle(a, [], {})
        target = self.base / "source"
        target.mkdir()
        subprocess.run(["tar", "xzf", a, "-C", target], check=True)
        self.assertEqual(bundle.verify(target)["intercaller"], self.meta["intercaller"])
        script = target / "run"
        for mutation in ("chmod", "change", "remove", "link"):
            with self.subTest(mutation=mutation):
                if mutation == "chmod":
                    script.chmod(0o644)
                elif mutation == "change":
                    script.write_bytes(b"bad")
                elif mutation == "remove":
                    script.unlink()
                else:
                    script.symlink_to(a)
                with self.assertRaises(ValueError):
                    bundle.verify(target)

    def test_reject_paths(self):
        for name in ("../src", ".git/config", "/tmp/x", "foo//bar", "a/../b", "a\nb"):
            with self.assertRaises(ValueError):
                bundle.check_path(name)

    def test_track_commit_only(self):
        run = lambda *args: bundle.git(self.base, *args)
        run("init", "-q")
        (self.base / "tracked").write_text("committed")
        run("add", "tracked")
        run("-c", "user.email=example@example.org", "-c", "user.name=Example", "commit", "-qm", "test")
        (self.base / "tracked").write_text("edit")
        (self.base / "private").write_text("ignored")
        self.assertEqual(list(bundle.sources(self.base, "HEAD", "src")),
                         [("src/tracked", b"committed", False)])
        self.assertEqual((self.base / "tracked").read_text(), "edit")

    def test_bad_compiler_input(self):
        (self.base / "c-intercal/ci").mkdir(parents=True)
        (self.base / "c-intercal/ci/build.sh").write_text("changed")
        with self.assertRaises(ValueError):
            bundle.native_recipe(self.base)

    def receipts(self):
        hashes = dict.fromkeys([*bundle.assets(), bundle.CREDITS], "b" * 64)
        hashes.update({"notices/" + k: v for k, v in bundle.reviewed_notices().items()})
        files = [{"type": "file", "name": k, "bom-ref": k,
                  "hashes": [{"alg": "SHA-256", "content": v}]} for k, v in hashes.items()]
        files.append({"type": "file", "bom-ref": bundle.SYSROOT + "!/lib/example.a"})
        doc = {"metadata": {"component": {"version": self.meta["intercaller"]}},
               "components": files}
        sbom = json.dumps(doc).encode()
        hashes[bundle.BOM] = bundle.sha(sbom)
        site = "".join(f"{v}  ./{k}\n" for k, v in sorted(hashes.items())).encode()
        return site, sbom

    def test_receipt_drift(self):
        site, sbom = self.receipts()
        revision = self.meta["intercaller"]
        first = site.splitlines(keepends=True)[0]
        for bad in (site + first, site[len(first):], site.replace(first[:64], b"0" * 64),
                    site + b"0" * 64 + b"  ./extra\n"):
            with self.assertRaisesRegex(ValueError, "site manifest"):
                bundle.check_receipts(bad, sbom, revision)
        with self.assertRaisesRegex(ValueError, "revision"):
            bundle.check_receipts(site, sbom, "d" * 40)
        notice = next(iter(bundle.reviewed_notices().values())).encode()
        changed = sbom.replace(notice, b"0" * 64)
        matching = site.replace(notice, b"0" * 64).replace(
            bundle.sha(sbom).encode(), bundle.sha(changed).encode())
        with self.assertRaisesRegex(ValueError, "unreviewed notice"):
            bundle.check_receipts(matching, changed, revision)
