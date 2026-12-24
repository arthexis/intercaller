# Disposable Linux builds

Run from the checkout root. Use a **new** destination with an existing
parent, outside scratch and without symlink components.

```sh
compiler=$(ci/build-native-toolchain.sh /var/tmp/native-review)
(cd /var/tmp/native-review && sha256sum -c SHA256SUMS)
python3 tests/contextual_native.py --compiler "$compiler"
```

The compiler lives under releases keyed by the pinned revision digest.
The evidence directory contains the exact upstream tarball, fork source
archive (including build scripts and licenses), both revisions, Intercaller
recipes and licensing. Preserve the original checkout including local changes
and unpushed commits. The standalone upstream benchmark builder likewise
exports only ick-native and its checksum to --build-dir. Keep its original
--source, configured headers, upstream licenses and tracked patches.

For an offline review of the **recipe**, see wasm/experimental-ci.yml.
A full local rehearsal needs its network, Chromium and tool prerequisites.

```sh
export INTERCALLER_BROWSERCC=/path/to/browsercc-browser-tested-candidate.zip
python3 ci/workspace.py --output /var/tmp/wasm-review -- bash wasm/rehearse.sh
(cd /var/tmp/wasm-review && sha256sum -c SHA256SUMS)
```

Only measurements, a site hash inventory, notices, source and recipes
survive browser acceptance. The site itself is disposable. Preserve any
separately held corresponding source for LLVM, WASI and other dependencies.
Hashes alone do not establish provenance or authorize redistribution.
No deployment, activation of a system compiler, or publication is involved.

## Lifecycle and GWay Box

The sole disposable pattern is
`<RUNNER_TEMP or /tmp>/intercaller-build-<numeric uid>/job-<32 lowercase hex>/`
under a trusted canonical temporary parent. Scope any future Box exclusion
to that private area and owned jobs. It covers SDK downloads, chunks,
extraction, temporary Git object stores, build trees, scratch sites, isolated
home, caches, logs and export staging. Never exclude all of /tmp, a runner
root, checkouts, installed SDKs, final releases, source archives, manifests
or evidence directories. Copy diagnostic evidence needing backup out first.

The supervisor runs trusted foreground recipes from the caller's current
directory. Use RUNNER_TEMP for scratch and INTERCALLER_RESULT only for
intended exports. Do not detach workers or put local work in scratch.
On success a fresh export is read back and SHA256SUMS is written last.
Treat incomplete destinations without that receipt as unverified.
Failure and handled INT, TERM or HUP clean the job. Build log tails are
limited to 8192 bytes. JSON on stderr reports sampled peak logical regular
file bytes (every 0.5 s plus final sample), remaining bytes and exit status.
Short spikes can be missed. External outputs and filesystem overhead are
excluded. This is not a physical write counter.

Use --keep before the command separator (or after the native destination)
to retain diagnostic scratch up to 8 GiB. Inspect it before another build.
At startup or with `python3 ci/workspace.py --collect`, unlocked recognized
jobs older than 24 hours or beyond the newest 8 GiB total are eligible for
removal. This includes leftovers after abrupt termination. There is no
timer. Locks are advisory. Unknown trees, changed identities, checkouts
and unsafe paths require manual review. Never point a cleanup command at
an old rehearsal, shared installation or repository.
