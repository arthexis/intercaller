"""Frozen Intercaller release gate. All paths are local to a disposable runner."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import urllib.request
import zipfile

REPO = "arthexis/intercaller"
REV = "c68889f4d4f508620cafb597a6993f586877e202"
TAG = "wasm-" + REV
PAIR = f"intercaller-{REV}.zip"
SOURCE = "intercaller-wasm-source.tar.gz"
FILES = {
    PAIR: (39136689, "f4d446ff88c3ebffcd30a072f71109d1bb71b8db87b54b3f0987b8f551422d74"),
    SOURCE: (9483659, "e90a3944b42af4e71ff649b12a7834cac3f3667bdf1887abcaeaa53cc016d0ed"),
    "site.sha256": (5910, "0ef0882e4cd15a81629ae0973c75eac5499cd09994ef3052b6ec0a260f3ab6b7"),
    "sbom.cdx.json": (48525, "818cd3e9e3c2a50cac665d24ecab2b56fa4a2006051b4d2cfc05a1908aeee924"),
    "SHA256SUMS": (378, "6e30baf7b8d97f5e461e3363c6c0a21f4ab0b64a170e3cd855c1d91e3aa9dfc1"),
}
NOTES = f"""Intercaller Wasm browser IDE at {REV}.

Check SHA256SUMS, extract {PAIR} in an empty directory and serve it with
`python3 -m http.server 8000 --bind 127.0.0.1`. Open http://127.0.0.1:8000/.
The matching source kit {SOURCE} is included and also available separately.
For recovery use npm 11.21.3 with umask 022 inside a private directory.
See wasm/RECOVERY.md. GitHub's automatic source snapshots omit dependencies.

Intercaller and C-INTERCAL are GPL-2.0-or-later where applicable.
See site/notices/ for third-party licenses and credits. No warranty.
SHA256SUMS provides integrity checks. No personal signature is claimed."""


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify(root):
    require({p.name for p in root.iterdir()} == set(FILES), "Unexpected asset set")
    failures = []
    for name, (size, digest) in FILES.items():
        path = root / name
        require(path.is_file() and not path.is_symlink(), name)
        with path.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        length = path.stat().st_size
        print(actual, length, name)
        if (length, actual) != (size, digest):
            failures.append(name)
    require(not failures, f"Audit mismatch: {failures}")
    with zipfile.ZipFile(root / PAIR) as pair:
        require(pair.read(SOURCE) == (root / SOURCE).read_bytes(), "Source mismatch")
        sbom = (root / "sbom.cdx.json").read_bytes()
        require(pair.read("site/sbom.cdx.json") == sbom, "SBOM mismatch")
        require(json.loads(sbom)["metadata"]["component"]["version"] == REV, "Revision")
        for line in (root / "site.sha256").read_text().splitlines():
            digest, name = line.split("  ./")
            require(hashlib.sha256(pair.read("site/" + name)).hexdigest() == digest, name)


def stage(result, root):
    root.mkdir(mode=0o700)
    lines = []
    for name in FILES:
        if name != "SHA256SUMS":
            src = result / name
            require(src.is_file() and not src.is_symlink(), name)
            shutil.copyfile(src, root / name)
            with src.open("rb") as stream:
                lines.append(hashlib.file_digest(stream, "sha256").hexdigest() + "  " + name + "\n")
    (root / "SHA256SUMS").write_text("".join(lines))
    verify(root)


def receive(container, root):
    # Never execute or extract arbitrary paths from a lower-privilege job.
    root.mkdir(mode=0o700)
    with zipfile.ZipFile(container) as bundle:
        require(len(bundle.namelist()) == len(FILES) and set(bundle.namelist()) == set(FILES), "Transport")
        for name, (size, _) in FILES.items():
            require(bundle.getinfo(name).file_size == size, name)
            (root / name).write_bytes(bundle.read(name))
    verify(root)


def api(path, body=None):
    cmd = ["gh", "api", f"repos/{REPO}/{path}"]
    if body is not None:
        cmd += ["-X", "PATCH", "--input", "-"]
    return json.loads(subprocess.check_output(
        cmd, input=json.dumps(body).encode() if body is not None else None, timeout=60))


def publish(root):
    verify(root)
    require(os.environ.get("GITHUB_REPOSITORY") == REPO and
            os.environ.get("GITHUB_REF") == "refs/heads/main" and
            os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch" and
            os.environ.get("CONFIRM_TAG") == TAG, "Manual main dispatch required")
    require(api("commits/main")["sha"] == os.environ["GITHUB_SHA"], "Workflow revision moved")
    require(api("commits/" + REV)["sha"] == REV, "Source revision")
    refs = "git/matching-refs/tags/" + TAG
    require(not api(refs), "Tag already exists")
    require(not any(r["tag_name"] == TAG for r in api("releases?per_page=100")), "Existing release")
    subprocess.run(["gh", "release", "create", TAG, "--repo", REPO, "--draft",
                    "--target", REV, "--title", "Intercaller Wasm · c68889f4",
                    "--notes", NOTES, *[str(root / n) for n in FILES]], check=True, timeout=300)
    drafts = [r for r in api("releases?per_page=100") if r["tag_name"] == TAG]
    require(len(drafts) == 1, "Inspect draft before resuming")
    path = "releases/" + str(drafts[0]["id"])
    draft = api(path)
    require(draft["draft"] and draft["target_commitish"] == REV and draft["tag_name"] == TAG,
            "Unexpected draft target")
    assets = draft["assets"]
    require(len(assets) == len(FILES) and {a["name"] for a in assets} == set(FILES), "Assets")
    for asset in assets:
        size, sha = FILES[asset["name"]]
        require(asset["size"] == size and asset["state"] == "uploaded" and
                asset["digest"] == "sha256:" + sha, asset["name"])
    require(not api(refs), "Tag appeared while preparing draft")
    result = api(path, {"draft": False})
    require(not result["draft"] and result["tag_name"] == TAG, "Check publication")
    print(result["html_url"])


def anonymous():
    base = f"https://github.com/{REPO}/releases/download/{TAG}/"
    for name, (size, sha) in FILES.items():
        for attempt in range(4):
            try:
                with urllib.request.urlopen(base + name, timeout=75) as response:
                    data = response.read(size + 1)
                break
            except OSError:
                if attempt == 3:
                    raise
                time.sleep(5)
        require((len(data), hashlib.sha256(data).hexdigest()) == (size, sha), name)
        print("Anonymous download matched", name)
    with urllib.request.urlopen(f"https://api.github.com/repos/{REPO}/commits/{TAG}", timeout=30) as r:
        require(json.load(r)["sha"] == REV, "Published tag mismatch")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("stage", "receive", "publish", "anonymous"))
    parser.add_argument("paths", nargs="*", type=Path)
    args = parser.parse_args()
    globals()[args.action](*args.paths)
