"""Assemble a deterministic private recovery archive from committed source."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import tarfile

from wasm.changes import check_pin, marked
from wasm.sbom import BOM, CREDITS, SYSROOT, reviewed_notices
from wasm.components import assets
from wasm.stage_browsercc import PACKAGE_SHA256, EVIDENCE, verified_bytes

ROOT = Path(__file__).resolve().parents[1]
BASE = "1f1710d5417a9e1419141bed7e6f0662190ee4d2"
ORIGINAL = "b38b62a61a3cb5b0d3ce9f2d09c97bd74796979d532615073025a7fff6be1715"
NATIVE = "324183fe638675bed135aca7369d2e22764fd6ee0f57ccc20c3b633f819df9ca"
EMSDK = "c0bb220cb6e6f4e0fabb6f6db9efd53390ef5e56"
EXTRA = {
    "emscripten": ("emscripten-core/emscripten", "7a5d93b50f6a3a35e85a0d2fc9e667b8498e6aed",
                   ["src", "system", "tools", "LICENSE", "AUTHORS", "README.md",
                    "emscripten-version.txt", "emcc", "emcc.py", "Makefile", "package.json",
                    "package-lock.json", "cmake"]),
    "shim": ("bjorn3/browser_wasi_shim", "4a55f2a519d0ddfa7e4609c42e0c9769c37c9ae8",
             ["src", "README.md", "LICENSE-APACHE", "LICENSE-MIT", "package.json",
              "package-lock.json", "tsconfig.json", ".swcrc"]),
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git(repo, *args):
    return subprocess.check_output(["git", "-C", repo, *args])


def check_path(name):
    path = PurePosixPath(name)
    if (not name or path.is_absolute() or str(path) != name or ".." in path.parts
            or ".git" in path.parts or "\\" in name or not name.isprintable()):
        raise ValueError(f"unsafe source path {name!r}")


def sources(repo, revision, prefix, paths=()):
    # No untracked content, local configuration, ref logs or repository history.
    raw = git(repo, "archive", "--format=tar", revision, "--", *paths)
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as tar:
        for entry in tar:
            if entry.isdir():
                continue
            if not entry.isfile():
                raise ValueError(f"unsupported source type: {entry.name}")
            yield prefix + "/" + entry.name, tar.extractfile(entry).read(), bool(entry.mode & 0o111)


def write_bundle(output, inputs, metadata):
    # gzip -n removes the host name and clock. Normalize tar metadata too.
    records = {}
    with output.open("xb") as dest, subprocess.Popen(
            ["gzip", "-n", "-6"], stdin=subprocess.PIPE, stdout=dest) as gzip:
        with gzip.stdin, tarfile.open(fileobj=gzip.stdin, mode="w|", format=tarfile.GNU_FORMAT) as tar:
            def add(name, data, executable=False):
                check_path(name)
                if name in records:
                    raise ValueError(f"duplicate source file: {name}")
                info = tarfile.TarInfo(name)
                info.size = len(data)
                info.mode = 0o755 if executable else 0o644
                tar.addfile(info, io.BytesIO(data))
                records[name] = {"sha256": sha(data), "executable": executable}

            for item in inputs:
                add(*item)
            doc = dict(metadata, files=records)
            add("SOURCE.json", (json.dumps(doc, sort_keys=True, indent=2) + "\n").encode())
        if gzip.wait():
            raise RuntimeError("source compression failed")


def check_receipts(site, sbom, revision):
    """Bind the complete outer site inventory to the archived CycloneDX files."""
    doc = json.loads(sbom)
    if doc["metadata"]["component"]["version"] != revision:
        raise ValueError("SBOM and build revision differ")
    notices = {"notices/" + name: value for name, value in reviewed_notices().items()}
    expected = set(assets()) | set(notices) | {CREDITS}
    files = {}
    for item in doc["components"]:
        if item["type"] != "file":
            continue
        name = item["bom-ref"]
        if name.startswith(SYSROOT + "!/"):
            continue  # The outer receipt covers the tar itself.
        if name != item["name"] or name in files or name not in expected:
            raise ValueError(f"unexpected SBOM file: {name}")
        entry, = item["hashes"]
        value = entry["content"]
        if entry["alg"] != "SHA-256" or not re.fullmatch("[a-f0-9]{64}", value):
            raise ValueError(f"invalid SBOM digest: {name}")
        if name in notices and value != notices[name]:
            raise ValueError(f"unreviewed notice: {name}")
        files[name] = value
    if files.keys() != expected:
        raise ValueError("incomplete SBOM file inventory")
    files[BOM] = sha(sbom)
    lines = site.decode().splitlines()
    if sorted(lines) != sorted(f"{value}  ./{name}" for name, value in files.items()):
        raise ValueError("site manifest differs from SBOM")


def verify(base):
    manifest = base / "SOURCE.json"
    if manifest.is_symlink() or not manifest.is_file():
        raise ValueError("missing source manifest")
    doc = json.loads(manifest.read_bytes())
    actual = {}
    for p in base.rglob("*"):
        if p.is_symlink() or not (p.is_file() or p.is_dir()):
            raise ValueError("unsafe source entry")
        if p.is_file() and p != manifest:
            name = p.relative_to(base).as_posix()
            check_path(name)
            actual[name] = {"sha256": sha(p.read_bytes()), "executable": bool(p.stat().st_mode & 0o111)}
    if actual != doc["files"] or not re.fullmatch("[a-f0-9]{40}", doc["intercaller"]):
        raise ValueError("source contents do not match the manifest")
    check_receipts((base / "site.sha256").read_bytes(), (base / BOM).read_bytes(),
                   doc["intercaller"])
    return doc


def native_recipe(base):
    # The original script requires git diff and a second download. Replace
    # exactly these two commands in the verified recipe, keeping its tree intact.
    recipe = (base / "c-intercal/ci/build.sh").read_bytes()
    if sha(recipe) != NATIVE or sha((base / "intercal_0.30.orig.tar.gz").read_bytes()) != ORIGINAL:
        raise ValueError("unexpected C-INTERCAL inputs")
    script = recipe.decode()
    fetch = next(line for line in script.splitlines() if line.startswith("curl "))
    diff = 'files=$(git -C "$root" diff --name-only 0.30 HEAD -- src buildaux/Makefile.am)'
    if script.count(diff) != 1:
        raise ValueError("unrecognized compiler overlay")
    return script.replace(fetch, 'cp "$root/../intercal_0.30.orig.tar.gz" "$work/upstream.tar.gz"').replace(
        diff, 'files=$(cat "$root/../overlay.txt")')


def prepare(base, work):
    doc = verify(base)
    if (doc["browsercc_sha256"] != PACKAGE_SHA256 or
            doc["compiler"] != (base / "intercaller/wasm/compiler-revision").read_text().strip()):
        raise ValueError("source pin mismatch")
    overlay = (base / "overlay.txt").read_text().splitlines()
    if not overlay or not all(re.fullmatch(r"src/[\w.-]+|buildaux/Makefile\.am", p)
                              and (base / "c-intercal" / p).is_file() for p in overlay):
        raise ValueError("invalid compiler overlay")
    # Pass the original script location as $0 so its root remains the snapshot.
    with (work / "native.sh").open("x") as out:
        out.write(native_recipe(base))
    return doc["intercaller"]


def create(work, result):
    revision = git(ROOT, "rev-parse", "HEAD").decode().strip()
    if git(ROOT, "status", "--porcelain", "--untracked-files=no"):
        raise ValueError("tracked source changes require a fresh committed rehearsal")
    compiler = (ROOT / "wasm/compiler-revision").read_text().strip()
    check_pin(compiler)
    fork = work / "c-intercal.git"
    if git(fork, "rev-parse", "0.30^{commit}").decode().strip() != BASE:
        raise ValueError("unexpected upstream tag")
    overlay = git(fork, "diff", "--name-only", BASE, compiler, "--", "src", "buildaux/Makefile.am")
    upstream = (result / "evidence/upstream.tar.gz").read_bytes()
    if sha(upstream) != ORIGINAL:
        raise ValueError("upstream digest mismatch")
    site = (result / "site.sha256").read_bytes()
    sbom = (result / "sbom.cdx.json").read_bytes()
    check_receipts(site, sbom, revision)

    def inputs():
        yield "README.md", (ROOT / "wasm/RECOVERY.md").read_bytes(), False
        yield "site.sha256", site, False
        yield "sbom.cdx.json", sbom, False
        yield "overlay.txt", overlay, False
        yield "intercal_0.30.orig.tar.gz", upstream, False
        yield from sources(ROOT, revision, "intercaller")
        for path, data, executable in sources(fork, compiler, "c-intercal"):
            yield path, marked(path.removeprefix("c-intercal/"), data), executable
        yield from sources(work / "emsdk.git", EMSDK, "emsdk")
        for name, (_, ref, paths) in EXTRA.items():
            yield from sources(work / (name + ".git"), ref, name, paths)
        raw = verified_bytes(Path(os.environ["INTERCALLER_BROWSERCC"]))
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as package:
            for entry in package:
                if entry.name.removeprefix("package/") in EVIDENCE | {"README.md", "dist/index.d.ts"}:
                    yield "browsercc/" + Path(entry.name).name, package.extractfile(entry).read(), False

    write_bundle(result / "intercaller-wasm-source.tar.gz", inputs(), {
        "intercaller": revision, "compiler": compiler, "compiler_base": BASE,
        "emsdk": EMSDK, "browsercc_sha256": PACKAGE_SHA256,
        **{name: ref for name, (_, ref, _) in EXTRA.items()}})


def fetch_extra(work):
    for name, (repo, ref, _) in EXTRA.items():
        dest = work / (name + ".git")
        dest.mkdir()
        git(dest, "init", "--bare", "--quiet")
        git(dest, "fetch", "--quiet", "--no-tags", "--depth=1", f"https://github.com/{repo}.git", ref)
        if git(dest, "rev-parse", "FETCH_HEAD").decode().strip() != ref:
            raise ValueError("source revision mismatch")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["create", "prepare", "verify"])
    mode = parser.parse_args().mode
    if mode == "verify":
        print(verify(ROOT.parent)["intercaller"])
    elif mode == "prepare":
        print(prepare(ROOT.parent, Path(os.environ["RUNNER_TEMP"])))
    else:
        work = Path(os.environ["RUNNER_TEMP"])
        fetch_extra(work)
        create(work, Path(os.environ["INTERCALLER_RESULT"]))
