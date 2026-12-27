"""Build a local paired ZIP or reconstruct its pinned BrowserCC input offline."""
import argparse
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from wasm.sbom import BOM, inventory
from wasm.source_bundle import ROOT, check_receipts, sha, verify
from wasm.stage_browsercc import DIST, EVIDENCE, MEMBER, verified_bytes

SOURCE = "intercaller-wasm-source.tar.gz"
LANDING = b"""<!doctype html><html lang="en"><meta charset="utf-8">
<title>Intercaller | Code and sources</title>
<h1>Intercaller</h1>
<p><a href="site/index.html">Open browser IDE</a> &middot;
<a href="intercaller-wasm-source.tar.gz" download>Download matching source and build instructions</a></p>
<p>Intercaller and C-INTERCAL are free software under GPL v2 or later where applicable.
Redistribution is permitted under the applicable licenses. No warranty.</p>
<p><a href="site/notices/index.html">Licenses and credits</a> &middot;
<a href="site/sbom.cdx.json">Component inventory</a> &middot;
<a href="SHA256SUMS">SHA-256 checksums</a></p></html>
"""


def site_files(site, base, revision):
    manifest = (base / "site.sha256").read_bytes()
    bom = (base / BOM).read_bytes()
    check_receipts(manifest, bom, revision)
    inventory(site, revision, verify=True)
    for line in sorted(manifest.decode().splitlines()):
        digest, name = line.split("  ./")
        data = (site / name).read_bytes()
        if sha(data) != digest:
            raise ValueError(f"site receipt mismatch: {name}")
        yield name, data


def pair(site, result):
    source = (result / SOURCE).read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        with tarfile.open(result / SOURCE, "r:gz") as archive:
            # Only the locally generated source kit, never arbitrary uploads.
            archive.extractall(root, filter="data")
        revision = verify(root)["intercaller"]
        for name in ("site.sha256", BOM):
            if (root / name).read_bytes() != (result / name).read_bytes():
                raise ValueError(f"source receipt mismatch: {name}")
    path = result / f"intercaller-{revision}.zip"
    checksums = []
    with ZipFile(path, "x") as output:
        def add(name, data):
            info = ZipInfo(name)
            info.external_attr = 0o100644 << 16
            output.writestr(info, data, compress_type=ZIP_DEFLATED)
            checksums.append(f"{sha(data)}  {name}\n")

        add("index.html", LANDING)
        add(SOURCE, source)
        for name, data in site_files(site, result, revision):
            add("site/" + name, data)
        add("SHA256SUMS", "".join(checksums).encode())


def restore(site, destination):
    """Run from the authenticated extracted source kit, outside the site."""
    base = ROOT.parent
    revision = verify(base)["intercaller"]
    with tempfile.TemporaryDirectory() as tmp:
        pkg = Path(tmp) / "package"
        (pkg / "dist").mkdir(parents=True)
        (pkg / "notices").mkdir()
        for name in EVIDENCE | {"README.md", "index.d.ts"}:
            target = pkg / "dist" if name == "index.d.ts" else pkg
            shutil.copyfile(base / "browsercc" / name, target / name)
        for name, data in site_files(site, base, revision):
            leaf = Path(name).name
            if name == "vendor/browsercc/" + leaf and leaf in DIST:
                target = pkg / "dist" / leaf
                target.write_bytes(data)
                if leaf.endswith(".wasm"):
                    target.chmod(0o755)
            elif name.startswith("notices/browsercc/") and leaf not in EVIDENCE:
                (pkg / "notices" / leaf).write_bytes(data)
        subprocess.run(["npm", "pack", "--offline", "--ignore-scripts",
                        "--pack-destination", tmp], cwd=pkg, check=True)
        raw = verified_bytes(Path(tmp) / Path(MEMBER).name)
        with destination.open("xb") as out:
            out.write(raw)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["pair", "restore"])
    parser.add_argument("site", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    (pair if args.action == "pair" else restore)(args.site.resolve(), args.destination)
