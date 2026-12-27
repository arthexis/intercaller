"""Offline inventory contracts. Fixtures contain no toolchains or executable code."""
import hashlib
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from wasm import sbom


class WasmInventory(unittest.TestCase):
    revision = "a" * 40

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.site = Path(tmp.name).resolve()
        self.pins = {k: "test" for k in ("browsercc_source", "llvm_source", "emscripten",
                                        "wasi_sdk", "emsdk_source", "emscripten_release",
                                        "wasi_sysroot_sha256", "wasi_builtins_sha256")}
        self.pins["files"] = {}
        for path in sbom.assets():
            f = self.site / path
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(b'fixture href="./notices/index.html"')
            if path == sbom.SYSROOT:
                with tarfile.open(f, "w") as tar:
                    for name in ("lib/wasm32-wasi/libc.a", "lib/wasm32-wasi/crt1.o"):
                        member = tarfile.TarInfo(name)
                        member.size = 1
                        tar.addfile(member, io.BytesIO(b"x"))
            if path.startswith("vendor/browsercc/"):
                self.pins["files"]["dist/" + f.name] = {"sha256": hashlib.sha256(f.read_bytes()).hexdigest()}
        self.locks = {}
        for path in sbom.reviewed_notices():
            f = self.site / "notices" / path
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(self.pins) if path == "browsercc/PROVENANCE.json" else path)
            self.locks[path] = hashlib.sha256(f.read_bytes()).hexdigest()
        lock = patch.object(sbom, "reviewed_notices", return_value=self.locks)
        lock.start()
        self.addCleanup(lock.stop)

    def test_document_and_coverage(self):
        doc = sbom.inventory(self.site, self.revision)
        self.assertEqual(doc, sbom.inventory(self.site, self.revision, True))
        self.assertEqual(doc["specVersion"], "1.6")
        refs = {c["bom-ref"] for c in doc["components"]}
        edges = {n["ref"]: set(n["dependsOn"]) for n in doc["dependencies"]}
        self.assertEqual(refs, set().union(*edges.values()))
        self.assertIn(sbom.SYSROOT + "!/lib/wasm32-wasi/libc.a", edges["wasi-libc"])
        for ref in ("clang", "lld"):
            self.assertIn("notices/llvm-support.txt", edges[ref])
        self.assertIn("tre", edges["musl"])
        self.assertIn("notices/musl-tre.txt", edges["tre"])
        self.assertIn("runtime/libick.a", edges["runtime"])
        self.assertIn("notices/ick-wrap.txt", edges["skeleton"])
        self.assertNotIn("notices/ick-wrap.txt", edges["runtime"])
        self.assertNotIn(str(self.site), json.dumps(doc))
        self.assertEqual({c["name"] for c in doc["components"] if c["type"] == "file"
                          and "!/" not in c["name"]},
                         {p.relative_to(self.site).as_posix() for p in self.site.rglob("*")
                          if p.is_file()} - {sbom.BOM})
        for name in self.locks:
            self.assertIn(f'href="{name}"', (self.site / sbom.CREDITS).read_text())

    def test_drift(self):
        sbom.inventory(self.site, self.revision)
        for name in ("notices/browsercc/LICENSE", "vendor/browsercc/clang.js", "ick.wasm",
                     "runtime/libick.a", sbom.CREDITS, sbom.BOM):
            p = self.site / name
            data = p.read_bytes()
            with self.subTest(name=name), self.assertRaises(ValueError):
                p.write_bytes(data + b"!")
                sbom.inventory(self.site, self.revision, True)
            p.write_bytes(data)
        with self.assertRaises(ValueError):
            sbom.inventory(self.site, "b" * 40, True)

    def test_unclassified_missing_or_linked(self):
        p = self.site / "extra"
        p.write_text("extra")
        with self.assertRaisesRegex(ValueError, "inventory drift"):
            sbom.inventory(self.site, self.revision)
        p.unlink()
        license_file = self.site / "notices/wasi-MIT.txt"
        license_file.unlink()
        with self.assertRaisesRegex(ValueError, "inventory drift"):
            sbom.inventory(self.site, self.revision)
        license_file.symlink_to(self.site / "index.html")
        with self.assertRaisesRegex(ValueError, "unsafe"):
            sbom.inventory(self.site, self.revision)


class SiteNotices(unittest.TestCase):
    def test_site_notice_sources(self):
        locks = sbom.reviewed_notices()
        root = sbom.HERE / "site_notices"
        for name in ("INTERCALLER.md", "llvm-support.txt", "musl-tre.txt"):
            content = (root / name).read_bytes()
            self.assertEqual(hashlib.sha256(content).hexdigest(), locks[name])
        self.assertIn("libick.a", (root / "INTERCALLER.md").read_text())
        self.assertNotIn("This source-only release", (root / "INTERCALLER.md").read_text())
