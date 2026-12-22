# Review: an optional BrowserCC CDN transport

Related: #5 and #14. This PR adds a probe and design review only. It does not
change the worker, asset origins, static staging, normal CI, compiler pin or
hosting policy. The current build remains local-only and source-only.

## Verified endpoint and bytes

Run `python3 wasm/cdn_probe.py` to compare the three heavy files under
`https://cdn.jsdelivr.net/npm/browsercc@0.1.1/dist/` with members of the
original npm archive pinned in `stage.sh`. The probe checks the archive's
SHA-512 integrity and then exact decoded bytes for each CDN object. It measures
HTTP payload transfer, not browser compile latency or a cold CDN edge.

One observed transfer from the review environment, requesting compressed
responses with the Arthexis origin: Clang 10,854,664 bytes, LLD 6,325,685,
sysroot 3,937,042. Total: 21,117,391 bytes (~20.1 MiB) of Brotli payload rather
than ~95 MB decoded. All three matched the pinned archive, returned wildcard
CORS and one-year immutable cache headers; the two compiler files used
`application/wasm`. These are observations, not promises for every browser,
edge, network or cache state. No C++ precompiled header is needed here.

## Recommended implementation after review

- Keep the worker, patched C-only BrowserCC driver/glue, WASI shim and
  Intercaller assets on the notebook origin after provenance review. Do not
  import the CDN's stock `index.js`: our driver intentionally invokes
  `clang`, not `clang++`, and stock loading uses relative URLs with no
  per-object verification hook.
- Use a deployment-controlled, fixed allowlist for these three data assets
  only. The optional loader must fetch without credentials or source data,
  reject redirects and mismatched sizes/hashes before compiling or extracting,
  and pass checked bytes into the Emscripten modules and sysroot reader.
  Do not establish trust by hashing an unpinned response on first use. Use
  the checked npm archive as the reference. On failure, stop with a useful
  diagnostic; any local fallback must use the identical checked version.
- Load the heavy path on explicit recompilation only. An article reading view
  and a published precompiled example must make zero BrowserCC CDN requests.
  Do not assume cache sharing across unrelated top-level sites. Measure
  cold transfer and time to first successful compile, warm edited compile,
  and same-source execution in Chromium. Test bad bytes, failed fetch, Stop,
  cache reuse, and parity with the local-only path before activation.
- CDN availability does not establish build reproducibility or license
  compliance. The package license does not settle its embedded Emscripten,
  LLVM and sysroot provenance. Keep the existing
  [distribution gate](third_party_notices/PROVENANCE.md) and the corresponding
  source review for our emitter/runtime. Do not enable public CDN use until
  these are resolved and the owner reviews the change.
