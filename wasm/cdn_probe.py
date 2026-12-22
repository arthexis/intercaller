#!/usr/bin/env python3
"""Opt-in review probe: compare CDN binaries with the pinned npm tarball.

Downloads are temporary. No JS or WASM is loaded or executed, and the browser
worker and public CI never call this probe.
"""
from concurrent.futures import ThreadPoolExecutor
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import tarfile
from tempfile import TemporaryDirectory


NPM = "https://registry.npmjs.org/browsercc/-/browsercc-0.1.1.tgz"
CDN = "https://cdn.jsdelivr.net/npm/browsercc@0.1.1/dist/"
ORIGIN = "https://arthexis.com"
# Same release tarball integrity pin as stage.sh.
INTEGRITY = (
    "zKSm2b10XjqRBPkY67rS5FK+YgcXd5CH2GRVwyK2+f7EOQRmHR0IN2lQCvJZQfTytSFbwFmlIpZaxSMFcE+jxw=="
)
ASSETS = ("clang.wasm", "lld.wasm", "sysroot.tar")


def digest(stream, algo):
    h = hashlib.new(algo)
    for block in iter(lambda: stream.read(1 << 20), b""):
        h.update(block)
    return h.digest()


def fetch(url, target, *, origin=None):
    headers = target.with_suffix(target.suffix + ".headers")
    args = [
        "curl", "--disable", "--silent", "--show-error", "--fail", "--compressed",
        "--proto", "=https", "--max-time", "60", "--max-filesize", "100000000",
        "--dump-header", str(headers), "--output", str(target),
        "--write-out", "%{http_code} %{size_download} %{time_total}",
    ]
    if origin:
        args.extend(["--header", f"Origin: {origin}"])
    status, transferred, elapsed = subprocess.check_output(
        [*args, url], text=True, timeout=65
    ).split()
    if status != "200":
        raise ValueError(f"expected direct HTTP 200 for {target.name}; got {status}")
    # Discard proxy CONNECT and informational blocks; keep the final response.
    response = headers.read_text(encoding="iso-8859-1").strip().split("\n\n")[-1]
    fields = {
        key.lower(): value.strip()
        for line in response.splitlines()
        if ":" in line
        for key, value in [line.split(":", 1)]
    }
    return fields, int(transferred), float(elapsed)


def probe(directory):
    bundle = directory / "browsercc.tgz"
    fetch(NPM, bundle)
    with bundle.open("rb") as source:
        if base64.b64encode(digest(source, "sha512")).decode("ascii") != INTEGRITY:
            raise ValueError("unexpected npm tarball integrity")
    with tarfile.open(bundle, "r:gz") as archive:
        expected = {}
        for name in ASSETS:
            member = archive.getmember(f"package/dist/{name}")
            if not member.isfile():
                raise ValueError(f"expected regular archive member: {name}")
            with archive.extractfile(member) as data:
                expected[name] = digest(data, "sha256"), member.size

    def inspect(name):
        target = directory / name
        headers, transferred, elapsed = fetch(CDN + name, target, origin=ORIGIN)
        with target.open("rb") as data:
            value = digest(data, "sha256")
        count = target.stat().st_size
        if (value, count) != expected[name]:
            raise ValueError(f"CDN bytes differ from pinned archive: {name}")
        if headers.get("access-control-allow-origin") not in ("*", ORIGIN):
            raise ValueError(f"unexpected CORS for {name}")
        mime = headers.get("content-type", "").split(";", 1)[0]
        if name.endswith(".wasm") and mime != "application/wasm":
            raise ValueError(f"unexpected WASM content type: {name}: {mime}")
        return {
            "asset": name, "sha256": value.hex(), "decoded_bytes": count,
            "download_bytes": transferred, "seconds": elapsed,
            "content_encoding": headers.get("content-encoding", "identity"),
            "cache_control": headers.get("cache-control"), "content_type": mime,
        }

    with ThreadPoolExecutor(max_workers=len(ASSETS)) as pool:
        return list(pool.map(inspect, ASSETS))


if __name__ == "__main__":
    with TemporaryDirectory(prefix="intercaller-cdn-") as tmp:
        print(json.dumps(probe(Path(tmp)), indent=2))
