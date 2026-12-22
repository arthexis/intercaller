# Experimental distribution notices (review pending)

BrowserCC 0.1.1 (MIT), WASI shim 0.4.2 (MIT OR Apache-2.0): package license files staged separately. BrowserCC source: https://github.com/BertalanD/browsercc . Its package build uses LLVM 20.1.2 and WASI SDK 25; the Emscripten build image is not pinned to a reproducible digest/version. The exact Emscripten runtime embedded in published BrowserCC binaries is not yet established. Do not distribute publicly pending verification or replacement by a pinned rebuild.

LLVM 20.1.2: https://github.com/llvm/llvm-project/tree/llvmorg-20.1.2 . WASI SDK 25 LLVM source: https://github.com/llvm/llvm-project/tree/ab4b5a2db582958af1ee308a790cfdb42bd24720 . wasi-libc: https://github.com/WebAssembly/wasi-libc/tree/574b88da481569b65a237cb80daf9a2d5aeaf82d . Licenses and third-party notices are included here. Emscripten 4.0.23 is the pinned toolchain for the C-INTERCAL emitter (not a verified BrowserCC build pin).

C-INTERCAL emitter and runtime source revision: https://github.com/arthexis/c-intercal/tree/7b133f0c1918ff55163b91d327ccfc0d2398e60d . Retain upstream GPL notices and applicable skeleton/runtime exceptions. Before distribution, provide complete corresponding source, modifications and build scripts as required by applicable GPL terms; a repository link alone is not treated as clearance. Independently authored Intercaller source is GPL-2.0-or-later where authorized; see the root LICENSING.md. Third-party terms remain unchanged. This package is an audit draft, not a license grant or release authorization.

## 0.1.1 archive investigation and pinned rebuild candidate

The [npm version record](https://registry.npmjs.org/browsercc/0.1.1)
identifies commit `86168bacf0fe7c662e3e65a2e3006ceb159cd0dc` (published
2025-04-19). The [exact Dockerfile](https://github.com/BertalanD/browsercc/blob/86168bacf0fe7c662e3e65a2e3006ceb159cd0dc/Dockerfile)
installs and activates Emscripten `latest`. Neither of the npm Wasm binaries
has a producers section, and the Clang binary identifies LLVM 20.1.2 at
`58df0ef89dd64126512e4ee27b4ac3fd8ddf6247`. The exact historic Emscripten
runtime remains unverified; do not guess a version from the npm publish date.

Compared the 0.1.1 sysroot to official WASI SDK 25 release archives:
- wasi-sysroot-25.0.tar.gz, SHA-256
  `d09c62c18efcddffe4b2fdd8c5830109cc8e36130cdbc9acdc0bd1b204c942bb`;
- libclang_rt.builtins-wasm32-wasi-25.0.tar.gz, SHA-256
  `13aca55665321200b9659b292615adf5110ace9e891ab94511badd970553ca18`.

All 1,251 regular files mapping to those exact archives matched by SHA-256
(after BrowserCC's path normalization, including the builtins library).
The remaining 265 are Clang headers or its generated C++ header shim; their
presence agrees with the upstream recipe but this is not a reproducible-build
attestation for the legacy package.

`wasm/rebuild_browsercc.sh` builds a new, separately versioned candidate
with the pinned BrowserCC and LLVM revisions, emsdk revision
`c0bb220cb6e6f4e0fabb6f6db9efd53390ef5e56` / Emscripten 4.0.23
(release `aaa43392544d695232b70eda706d751f18980c2a`), and the hash-pinned
official WASI archives. It preserves the upstream source and licenses,
records exact output hashes, tests the toolchain, and packs it locally.
The GitHub review workflow uploads only source and hash evidence, **not
binaries**, and cannot publish to npm or Pages. The proposed npm name is
`@arthexis/browsercc`; verify scope ownership, package size, licenses,
actual toolchain output and browser acceptance before publication.

`wasm/source-bundle.sh` prepares exact tracked C-INTERCAL and Intercaller
source snapshots plus the verified original generated-source tarball and
rebuild instructions. Publish the actual corresponding source bundle
alongside the *matching* future emitter/runtime binaries, with full
applicable notices and a reproducible build manifest, not the source of an
unrelated version. The old binary gate remains; the new candidate requires
successful build/testing and a reviewed notices/manifest before distribution.
