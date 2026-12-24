"""Stage the reviewed BrowserCC rebuild from private local input only."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import tarfile
import zipfile

# GitHub Actions run 51070656394, artifact 17556556868. Pin the package
# independently of any manifest supplied by its producer.
ZIP_SHA256 = "9bcdeae695721a5ac0d3af5a5ab638d508ac09870384fd0d7de616feda483ec2"
PACKAGE_SHA256 = "d4ab79700b4e767e894f0f166a4c9e0c7a4a3312bbb7737d1dfeaf473b3a475f"
MEMBER = "browsercc-candidate/arthexis-browsercc-0.1.1-arthexis.1.tgz"
DIST = {"index.js", "clang.js", "clang.wasm", "lld.js", "lld.wasm", "sysroot.tar"}
EVIDENCE = {"browsercc-source.tar.gz", "rebuild_browsercc.sh", "emcc-version.txt",
            "PROVENANCE.json", "package.json", "LICENSE", "ARTHEXIS-NOTICES.md"}


def verified_bytes(path):
    # Check an immutable snapshot before parsing either container.
    with path.open("rb") as stream:
        raw = stream.read(32 * 1024 * 1024 + 1)
    if hashlib.sha256(raw).hexdigest() == ZIP_SHA256:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            raw = archive.read(MEMBER)
    if hashlib.sha256(raw).hexdigest() != PACKAGE_SHA256:
        raise ValueError("expected the reviewed @arthexis/browsercc 0.1.1-arthexis.1 archive")
    return raw


def stage(path, site, evidence):
    raw = verified_bytes(path)
    vendor = site / "vendor/browsercc"
    notices = site / "notices/browsercc"
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as archive:
        members = {}
        for member in archive:
            name = member.name.removeprefix("package/")
            if (not member.isfile() or member.name != "package/" + name
                    or name in members or name.startswith("/") or ".." in name.split("/")):
                raise ValueError("invalid package member")
            members[name] = member

        def read(name):
            return archive.extractfile(members[name]).read()

        meta = json.loads(read("package.json"))
        if (meta.get("name"), meta.get("version")) != ("@arthexis/browsercc", "0.1.1-arthexis.1"):
            raise ValueError("unexpected package identity")
        manifest = json.loads(read("PROVENANCE.json"))["files"]
        expected = {"dist/" + n for n in DIST | {"index.d.ts"}}
        if set(manifest) != expected or {n for n in members if n.startswith("dist/")} != expected:
            raise ValueError("unexpected BrowserCC inventory")

        site.mkdir()
        vendor.mkdir(parents=True)
        notices.mkdir(parents=True)
        evidence.mkdir()
        for name, entry in manifest.items():
            data = read(name)
            if len(data) != entry["bytes"] or hashlib.sha256(data).hexdigest() != entry["sha256"]:
                raise ValueError(f"BrowserCC provenance mismatch for {name}")
            if Path(name).name in DIST:
                (vendor / Path(name).name).write_bytes(data)
        for name in EVIDENCE:
            (evidence / name).write_bytes(read(name))
        for name in ("LICENSE", "ARTHEXIS-NOTICES.md", "PROVENANCE.json"):
            (notices / name).write_bytes(read(name))
        for name in members:
            if name.startswith("notices/"):
                (notices / Path(name).name).write_bytes(read(name))
        (evidence / "package.sha256").write_text(f"{PACKAGE_SHA256}  {Path(MEMBER).name}\n")
    print(f"Verified @arthexis/browsercc 0.1.1-arthexis.1 sha256={PACKAGE_SHA256}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("archive", "site", "evidence"):
        parser.add_argument(argument, type=Path)
    args = parser.parse_args()
    stage(args.archive, args.site, args.evidence)
