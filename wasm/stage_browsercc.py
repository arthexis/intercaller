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
    seen = set()
    expected = {"dist/" + n for n in DIST | {"index.d.ts"}}
    hashes = {}
    # The package digest is already pinned. Stream in physical order so
    # reading the notices never causes another pass over the Wasm payloads.
    site.mkdir()
    vendor.mkdir(parents=True)
    notices.mkdir(parents=True)
    evidence.mkdir()
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r|gz") as archive:
        for member in archive:
            name = member.name.removeprefix("package/")
            if (not member.isfile() or member.name != "package/" + name
                    or name in seen or name.startswith("/") or ".." in name.split("/")):
                raise ValueError("invalid package member")
            seen.add(name)
            data = archive.extractfile(member).read()
            if name.startswith("dist/"):
                if name not in expected:
                    raise ValueError("unexpected BrowserCC inventory")
                hashes[name] = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
                if Path(name).name in DIST:
                    (vendor / Path(name).name).write_bytes(data)
            if name in EVIDENCE:
                (evidence / name).write_bytes(data)
            if name in {"LICENSE", "ARTHEXIS-NOTICES.md", "PROVENANCE.json"}:
                (notices / name).write_bytes(data)
            if name.startswith("notices/"):
                with (notices / Path(name).name).open("xb") as output:
                    output.write(data)
            del data

    if not EVIDENCE.issubset(seen) or set(hashes) != expected:
        raise ValueError("incomplete BrowserCC package")
    meta = json.loads((evidence / "package.json").read_bytes())
    if (meta.get("name"), meta.get("version")) != ("@arthexis/browsercc", "0.1.1-arthexis.1"):
        raise ValueError("unexpected package identity")
    if hashes != json.loads((evidence / "PROVENANCE.json").read_bytes()).get("files"):
        raise ValueError("BrowserCC provenance mismatch")
    (evidence / "package.sha256").write_text(f"{PACKAGE_SHA256}  {Path(MEMBER).name}\n")
    print(f"Verified @arthexis/browsercc 0.1.1-arthexis.1 sha256={PACKAGE_SHA256}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("archive", "site", "evidence"):
        parser.add_argument(argument, type=Path)
    args = parser.parse_args()
    stage(args.archive, args.site, args.evidence)
