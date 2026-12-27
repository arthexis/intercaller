# Private Intercaller Wasm source recovery

This is a source and verification kit for a specific rehearsal. It contains
no staged site, installed SDK or BrowserCC compiler package. Check the
archive SHA-256 against the independently retained receipt before unpacking
or running anything. The inner manifest detects drift, not authorship.

## Inputs

Use Ubuntu 24.04 x86-64, GNU tar, gzip, patch, make, GCC, clang-18,
llvm-18, Python 3 with venv and jsonschema, Node and npm, OpenSSL and
Chrome or Chromium. Allow network access for websockets 10.4, the
Emscripten 4.0.23 tool distribution and the SHA-512 pinned WASI shim
0.4.2 npm archive. This is a clean checkout-free build, not an offline
installation. No Git history, local package caches or server are required.

For older or unpaired kits use the private BrowserCC candidate ZIP from Actions artifact
17556556868 or its unchanged arthexis-browsercc-0.1.1-arthexis.1.tgz.
The latter has SHA-256
`d4ab79700b4e767e894f0f166a4c9e0c7a4a3312bbb7737d1dfeaf473b3a475f`.
The old INTERCAL source snapshot inside the ZIP is ignored.

## Paired release without private access

Obtain the paired ZIP and matching source download for the same revision.
Verify their externally authenticated hashes before extraction. Use a
fresh private scratch directory and absolute paths. Extract the ZIP to
pair/ and check (cd pair && sha256sum -c SHA256SUMS). Compare the separate
download to pair/intercaller-wasm-source.tar.gz. Use Node and npm 11.21.3
for the offline packing step. No registry or Actions access is needed for
this step. Keep the temporary package outside both extracted trees.

```sh
set -eu
mkdir source
tar --no-same-owner -xzf pair/intercaller-wasm-source.tar.gz -C source
export INTERCALLER_BROWSERCC="$PWD/reconstructed.tgz"
site="$PWD/pair/site"
out="$PWD/verified"
cd source/intercaller
python3 -B -m wasm.delivery restore "$site" "$INTERCALLER_BROWSERCC"
python3 -B ci/workspace.py --output "$out" -- bash wasm/rehearse.sh --recover
(cd "$out" && sha256sum -c SHA256SUMS)
cmp ../site.sha256 "$out/site.sha256"
cmp ../sbom.cdx.json "$out/sbom.cdx.json"
```

The restore command checks the kit, all site receipts and the package
digest. It combines the six shipped vendor assets and notices with the
driver declaration, README and packaging evidence in browsercc/. It
does not publish anything. See wasm/DISTRIBUTION.md for source provenance
and an independent build path.

## Rebuild with an existing input

Use an empty directory outside a checkout, with the archive and external
input in separate locations. Set the three variables to absolute paths
and the trusted digest. Use a new output directory each time.

```sh
set -eu
export INTERCALLER_BROWSERCC=/private/browsercc-candidate.zip
archive=/private/intercaller-wasm-source.tar.gz
expected=REPLACE_WITH_TRUSTED_SHA256
printf '%s  %s\n' "$expected" "$archive" | sha256sum -c -
mkdir source
tar --no-same-owner -xzf "$archive" -C source
out="$PWD/verified"
cd source/intercaller
python3 -B -m wasm.source_bundle verify
python3 -B ci/workspace.py --output "$out" -- bash wasm/rehearse.sh --recover
(cd "$out" && sha256sum -c SHA256SUMS)
cmp ../site.sha256 "$out/site.sha256"
```

The build verifies all kit files and executable bits before and after
the test. It uses a private copy of the SDK launcher. The native compiler
recipe is adapted in memory from a digest-checked script. Only its original
tarball download and Git overlay query change. overlay.txt records the
tracked changes between the original 0.30 tag and the pinned fork. The
source tree remains unchanged. The Wasm compiler patch still applies to
a disposable script. Chromium exercises the result. The entire sorted
site manifest and CycloneDX inventory must match before export. Browser
timings are not build inputs. Successful scratch cleanup removes the site.

## Source map and limits

SOURCE.json records revisions, file digests and executable bits. The
intercaller/ and c-intercal/ directories derive from tracked snapshots. The fork overlay and .gitignore carry additional dated comments from wasm/changes.py. The
verified original intercal_0.30.orig.tar.gz also supplies pre-generated
sources. The four .bin files under c-intercal/src are input character
tables. emsdk/ contains the launcher. emscripten/ includes system libraries,
JavaScript runtime, tools, licenses and build materials for the reviewed
4.0.23 revision. shim/ contains the adapter TypeScript and build inputs.
browsercc/ includes the original driver source archive, rebuild recipe,
manifest, notices and license. See sbom.cdx.json and the pinned input
manifest for upstream LLVM, WASI SDK, wasi-libc and builtins references.

This test reuses the exact reviewed BrowserCC package. It does not compile
LLVM from scratch, mirror all third-party toolchains or authorize public
distribution. Recheck licensing and regenerate this kit for any new revision.

Bundle creation and the verify command both compare the complete set of
site paths and SHA-256 digests with the CycloneDX file entries and the
digest of the inventory itself. Notice digests must also match the reviewed
lock. Nested sysroot objects are covered by the outer tar digest here.
Only a fresh rebuild checks these receipts against actual generated bytes.
