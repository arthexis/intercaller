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

## Driver experiment (actual WASM, Node 24)

Use a fully staged local site and the same verified npm archive:

```sh
node wasm/driver_probe.mjs /path/to/site /path/to/browsercc-0.1.1.tgz
```

The probe copies the staging directory, verifies the three large binaries against
the pinned archive, exercises the real worker in fresh Node processes and checks
literal output, stdin and library arithmetic via NEXT. The test-only file fetch
adapter reads local assets; this is not a Chromium or CDN-loading test.

A run with our locally built C-INTERCAL 0.35 emitter/runtime and BrowserCC
0.1.1 produced these results:

| Driver | Result |
| --- | --- |
| Patched `clang` | All three cases passed: 42, 17, 5 |
| Original `clang++` | Rejects `-std=gnu11` in C++ mode |
| Original with `-x c` | Same rejection (the filename precedes the flags) |
| Original with `--driver-mode=gcc` | All three cases passed: 42, 17, 5 |

This is evidence that no change to the generated C or the BrowserCC driver code
is necessary to select C mode. In a subsequent implementation, the worker can
pass `--driver-mode=gcc` and staging can omit the two driver substitutions,
subject to the pinned-emitter full browser regression. Chromium could not be
launched in this environment (the installed executable was missing). Browser
parity, caching, stop/retry and CDN loading tests still need to run.

## Recommended implementation after review

- Keep the worker, BrowserCC driver/glue, WASI shim and Intercaller assets
  on the notebook origin after provenance review. Prefer the unpatched driver
  with explicit `--driver-mode=gcc` once browser parity is verified. Do not
  import the CDN's stock `index.js` directly: stock loading uses relative
  URLs with no per-object verification hook.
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
