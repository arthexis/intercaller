# Experimental client-side IDE

Related to #5 and c-intercal #20. This is an additive build target, not a replacement
for the ordinary native CLI or local IDE. The static site reuses the existing editor,
compile-on-edit, diagnostics, stdin, Run and Stop UI.

Emscripten builds the actual C-INTERCAL compiler (C emitter). The pinned @arthexis/browsercc rebuild
runs Clang/LLD in WebAssembly to compile that C against the prebuilt WASI runtime.
Browser WASI shim 0.4.2 runs a fresh module instance with explicit stdin/stdout.
No compiler RPC, live providers, credentials, deployment, or containers. The emitter and browser compiler inputs are pinned. The page fetches local static assets only.

The initial scope is ordinary INTERCAL, not external C bindings or full language
coverage. A Worker handles compile and run, Stop terminates it, and a 60-second
prototype deadline bounds the entire job. One exact-source module is cached.
Runtime memory is limited; LLVM itself is a large download (about 95 MB uncompressed
for compiler, linker and sysroot). CI measures three fresh Chromium profiles, ten distinct warm edits (including
250 ms debounce), and ten same-source cached runs. Report median, nearest-rank
p95, maximum and raw samples. The asset report counts exact raw and estimated
gzip bytes (not network transfer). Full license and provenance review
of the LLVM/sysroot distribution is required before publishing the bundle.

Reproduction: see wasm/experimental-ci.yml; the CI server is static GET-only,
temporary, and never compiles source on the host. The native backend is unchanged.

The current compiler pin `7b133f0` is an ancestor of C-INTERCAL main merge
`b2238973d50701f626ead1b33935253ebfc0c331` (#22/#25/#26). The later
merge adds opt-in stable callback identity and an experimental Linux/GCC
cache-session research API. That API assumes a trusted local compiler and
private filesystem; it is not used by this browser worker. Updating the WASM
pin requires a fresh cross-build and browser/native differential validation.

Run `node wasm/worker_test.mjs` for the isolated worker cache and fetch-retry
contracts; this does not substitute for real browser acceptance. The cache
retains successful diagnostics with the exact-source module and creates a
fresh guest for each run. A failed runtime download can be retried.

## Source-only experiment

No compiler binaries, SDK archives, sysroots, prebuilt WASI runtime or hosted
site are distributed by this repository. The inactive build recipe is retained
for review, not activation. Public CI runs only the synthetic worker tests;
full browser acceptance and reproducible provenance/corresponding-source
clearance remain separate gates. No live provider or credential integration.

For local rehearsal and evidence retention see [build workspaces](../docs/build-workspaces.md).

## Reproducing the emitter

Install GNU patch along with the prerequisites in experimental-ci.yml.
The pinned fork builds a temporary copy of perpet.c for its Wasm ABI
adaptations. Clang expands the assertion file name to that absolute path.
compiler-paths.patch maps the scratch prefix to /intercaller/wasm during
preprocessing. The rehearsal checks the recipe digest before applying the
patch to a disposable copy and checks the resulting diagnostic path.
Assertions and the linker output remain intact. Review the patch and the
digest together when updating the fork.

Run each rehearsal in a fresh workspace. Compare the ick.wasm entry in
site.sha256 across runs, then compare the complete site.sha256 files.
These hashes cover the original files before compression. The outer
SHA256SUMS also covers timing measurements which vary between runs.

## Private BrowserCC input

Set INTERCALLER_BROWSERCC to an absolute local path to the original
browsercc-browser-tested-candidate ZIP (artifact 17556556868 from
[the pinned rebuild](https://github.com/arthexis/intercaller/actions/runs/51070656394))
or its unchanged browsercc-candidate/arthexis-browsercc-0.1.1-arthexis.1.tgz.
Keep the archive outside scratch. See [build workspaces](../docs/build-workspaces.md).
The private copy remains usable after Actions retention expires. There is
no fallback to an npm BrowserCC, a CDN, or an SDK rebuild. The shim still
comes from its pinned npm release.

The ZIP also has an older INTERCAL source snapshot. The staging code ignores
it. Use the current Intercaller and C-INTERCAL sources for this rehearsal.
The browsercc/ receipt contains the original BrowserCC sources, recipe,
license, version record, manifest and package digest. For an intentional
upgrade, review a new archive, update both pins and the version check,
and rerun Chromium before accepting it. No package scripts are invoked.

## Licenses, credits and inventory

The private rehearsal builds a linked credits page at notices/index.html
and a CycloneDX 1.6 JSON inventory at sbom.cdx.json. Both are kept in
the verified results (the credits under evidence/notices). The editor
links to the credits. Open them locally after staging. No external fetch
is needed to read the notices. Source links are optional navigation.

The inventory records the Intercaller commit, C-INTERCAL revision, BrowserCC
package digest, upstream component references, applicable license expressions
and notice paths. The sysroot and wasi-libc have multiple terms. Their
component notices take precedence over any short summary. Component edges
describe included materials and their attributions, not necessarily runtime
calls. Allocator credits are retained at the source-package level. Unknown
individual versions are omitted. See components.py for the mapping.

File entries hash the exact site payload, credits and notices. The full tar
digest covers all sysroot headers. Paths with a !/ separator identify
libraries and startup objects inside the tar without extracting them.
The SBOM excludes itself. The outer site.sha256 includes the SBOM.
Run the following against the finished site from the same revision.

```sh
python3 -m wasm.sbom --verify "$SITE" "$(git rev-parse HEAD)"
```

A new component requires an explicit owner and attribution. Compare changed
license texts to the pinned input before updating notices.sha256. Review
the flags and recipe changes when updating the compiler. The Bison notice
is from prebuilt/parser.c in the verified 0.30 archive (trailing spaces
removed). The separate ick-wrap.c permission comes from the pinned fork.
The license text for Intercaller and C-INTERCAL is identical. BrowserCC's
package includes LLVM, Emscripten and WASI notices used by multiple components.

This inventory covers staged distribution materials. It is not a full build
host inventory, a redistribution approval, or a substitute for a corresponding
source bundle. Before distribution, reconcile any upstream changes and
verify a clean rebuild from the matching source and build instructions.

## Private source recovery rehearsal

From a clean checkout with the private input described above, add
`--bundle` after `bash wasm/rehearse.sh` inside the workspace command.
This explicitly fetches pinned Emscripten and shim sources in scratch.
The verified output also contains intercaller-wasm-source.tar.gz.
Retain SHA256SUMS separately. Follow [RECOVERY.md](RECOVERY.md) in a new
directory with only the authenticated archive and external prerequisites.
No binary upload or publication step is part of either command.

## Additional browser notices

Keep the source checkout disclosure separate from the browser build.
The additional files in site_notices/ are staged alongside the original
vendor notices. The BrowserCC tarball stays unchanged. Its own redistribution
requires a separate review. Recheck the LLVM Support notices against the
listed paths at the pinned LLVM commit and the TRE notice against all four
listed files at the wasi-libc pin. Retain the full license blocks when
updating notices.sha256. The inventory does not determine which individual
functions survived linking. Generate fresh receipts after changing notices.

For local paired ZIP builds, source delivery and release review see [DISTRIBUTION.md](DISTRIBUTION.md).
