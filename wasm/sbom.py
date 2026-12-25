"""Build and recheck the static site's CycloneDX inventory without network access."""
import argparse
import hashlib
from html import escape
import json
from pathlib import Path
import re
import tarfile

from wasm.components import assets, catalog
from wasm.stage_browsercc import PACKAGE_SHA256

HERE = Path(__file__).resolve().parent
CREDITS = "notices/index.html"
BOM = "sbom.cdx.json"
SYSROOT = "vendor/browsercc/sysroot.tar"


def digest(stream):
    h = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        h.update(chunk)
    return h.hexdigest()


def reviewed_notices():
    entries = {}
    for line in (HERE / "notices.sha256").read_text().splitlines():
        checksum, path = line.split("  ")
        if path in entries or not re.fullmatch("[a-f0-9]{64}", checksum):
            raise ValueError("invalid notice lock")
        entries[path] = checksum
    return entries


def credits(components):
    parts = ['<!doctype html><html lang="en"><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width, initial-scale=1">',
             '<title>Intercaller · Licenses and credits</title>',
             '<style>body{font:1rem/1.55 system-ui;max-width:52rem;margin:auto;padding:1rem;'
             'overflow-wrap:anywhere}h2{border-top:1px solid #aaa;padding-top:1rem}</style>',
             '<a href="../index.html">Intercaller</a> · <a href="../sbom.cdx.json">CycloneDX inventory</a>',
             '<h1>Licenses and credits</h1>',
             '<p>Experimental build for private review. Distributed components retain their own terms. '
             'The links identify sources and notices. See the matching private source bundle for build instructions.</p>']
    for ref, c in sorted(components.items()):
        parts.append(f'<h2 id="{ref}">{escape(c.name)} {escape(c.version)}</h2>')
        parts.append(f'<p>{escape(c.license or "Multiple terms, see notices")} · '
                     f'<a href="{escape(c.source)}">Source</a></p><p>{escape(c.attribution)}</p>')
        parts.append(" · ".join(f'<a href="{escape(n)}">{escape(n)}</a>' for n in c.notices))
    return ("\n".join(parts) + "\n</html>\n").encode()


def component(ref, c):
    result = {"type": "application" if ref == "intercaller" else "library",
              "bom-ref": ref, "name": c.name, "description": c.attribution,
              "externalReferences": [{"type": "website", "url": c.source}],
              "properties": [{"name": "intercaller:notice", "value": "notices/" + n}
                             for n in c.notices]}
    if c.version:
        result["version"] = c.version
    if c.license:
        result["licenses"] = [{"expression": c.license}]
    else:
        result["licenses"] = [{"license": {"name": "Multiple terms, see component notices"}}]
    return result


def sysroot_objects(path):
    # Treat the complete tar as a hashed input. Inventory linkable objects
    # separately, without unpacking its headers or following archive links.
    with tarfile.open(path, "r|") as archive:
        for entry in archive:
            if entry.isdir():
                continue
            if not entry.isfile() or entry.name.startswith("/") or ".." in entry.name.split("/"):
                raise ValueError("unsafe sysroot member")
            if entry.name.endswith((".a", ".o")):
                owner = ("wasi-llvm" if entry.name.startswith(("lib/clang/", "lib/wasm32-wasi/libc++"))
                         else "wasi-libc")
                yield SYSROOT + "!/" + entry.name, owner, digest(archive.extractfile(entry))


def inventory(site, revision, verify=False):
    if not re.fullmatch("[a-f0-9]{40}", revision) or site.resolve() != site.absolute():
        raise ValueError("expected a full source commit and canonical site")
    files = {}
    for p in site.rglob("*"):
        if p.is_symlink() or not (p.is_file() or p.is_dir()):
            raise ValueError("unsafe site entry")
        if p.is_file():
            files[p.relative_to(site).as_posix()] = p
    locks = reviewed_notices()
    owners = assets()
    expected = set(owners) | {"notices/" + n for n in locks}
    if verify:
        expected.update((BOM, CREDITS))
    if set(files) != expected:
        raise ValueError(f"site inventory drift: {sorted(set(files) ^ expected)}")

    hashes = {}
    for name, path in files.items():
        if not path.stat().st_size:
            raise ValueError(f"empty file: {name}")
        with path.open("rb") as stream:
            hashes[name] = digest(stream)
    for name, value in locks.items():
        if hashes["notices/" + name] != value:
            raise ValueError(f"notice changed: {name}")
    pins = json.loads(files["notices/browsercc/PROVENANCE.json"].read_bytes())
    for name in owners:
        if name.startswith("vendor/browsercc/"):
            if hashes[name] != pins["files"]["dist/" + Path(name).name]["sha256"]:
                raise ValueError(f"vendor drift: {name}")
    components = catalog(revision, pins)
    if {n for c in components.values() for n in c.notices} != set(locks):
        raise ValueError("notice attribution mismatch")
    if b'href="./notices/index.html"' not in files["index.html"].read_bytes():
        raise ValueError("missing attribution link")

    page = credits(components)
    hashes[CREDITS] = hashlib.sha256(page).hexdigest()
    owners[CREDITS] = "intercaller"
    nodes = {ref: component(ref, c) for ref, c in components.items()}
    edges = {ref: set(c.requires) | {"notices/" + n for n in c.notices}
             for ref, c in components.items()}
    nodes["browsercc"]["hashes"] = [{"alg": "SHA-256", "content": PACKAGE_SHA256}]
    nodes["browsercc"]["properties"].append({"name": "intercaller:hash-scope", "value": "npm tarball"})
    for ref, keys in {"emscripten": ("emsdk_source", "emscripten_release"),
                      "sysroot": ("wasi_sysroot_sha256", "wasi_builtins_sha256")}.items():
        nodes[ref]["properties"].extend({"name": "intercaller:" + k, "value": pins[k]} for k in keys)
    for path, ref in owners.items():
        edges[ref].add(path)
    for path, ref, checksum in sysroot_objects(files[SYSROOT]):
        if path in hashes:
            raise ValueError("duplicate sysroot object")
        hashes[path] = checksum
        edges[ref].add(path)
    for path, checksum in hashes.items():
        if path != BOM:
            nodes[path] = {"type": "file", "bom-ref": path, "name": path,
                           "hashes": [{"alg": "SHA-256", "content": checksum}]}
    if set().union(*edges.values()) - nodes.keys():
        raise ValueError("unresolved dependency")
    doc = {"bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
           "metadata": {"component": nodes.pop("intercaller")},
           "components": [nodes[k] for k in sorted(nodes)],
           "dependencies": [{"ref": key, "dependsOn": sorted(edges[key])} for key in sorted(edges)]}
    payload = (json.dumps(doc, indent=2, sort_keys=True) + "\n").encode()
    for name, data in ((CREDITS, page), (BOM, payload)):
        if verify:
            if files[name].read_bytes() != data:
                raise ValueError(f"generated file drift: {name}")
        else:
            with (site / name).open("xb") as out:
                out.write(data)
    return doc


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", type=Path)
    parser.add_argument("revision")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    inventory(args.site, args.revision, args.verify)
