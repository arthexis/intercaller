# Paired Wasm delivery review

This is an opt-in local build. It does not upload files, publish a package,
change the active CI workflow or confer release approval. Use a clean
committed checkout. Select the reviewed BrowserCC input as described in
README.md. Run with a new absolute output directory outside the checkout.

```sh
python3 -B ci/workspace.py --output "$OUT" -- bash wasm/rehearse.sh --pair
(cd "$OUT" && sha256sum -c SHA256SUMS)
```

Only --pair exports an executable ZIP. The other modes retain their
source and verification scope. The ZIP root offers the source archive and
the browser IDE together. Its checksums cover both. Use RECOVERY.md to
rebuild with the extracted site, without an Actions token. Serve on
loopback for acceptance. Check the source link, credits and Run control.

## Evidence of provenance

* The [project grant](https://github.com/arthexis/intercaller/commit/5ed60e3da99a44c135ebafad5acc5daca64d769a)
  on 2026-12-06 covers independently authored code where authorized.
  The [IDE](https://github.com/arthexis/intercaller/commit/1ee7e21)
  dates to 2026-12-05 and its [browser adapter](https://github.com/arthexis/intercaller/commit/3d6698a)
  to 2026-12-06. Through b5bb12ca, 85 commits have arthexis-associated
  author labels. [7dc759d](https://github.com/arthexis/intercaller/commit/7dc759d)
  and [e3e23e0](https://github.com/arthexis/intercaller/commit/e3e23e0)
  also credit Intercaller. Those changes concern installation and packaging.
  Identity labels and coauthor trailers do not prove ownership. Confirm
  authority for pre-grant work, imported examples and employer or client work.
* The [fork comparison](https://github.com/arthexis/c-intercal/compare/1f1710d5417a9e1419141bed7e6f0662190ee4d2...7b133f0c1918ff55163b91d327ccfc0d2398e60d)
  has 139 commits beyond 0.30. See FORK.md for the fork grant. changes.py
  adds the recorded author dates for the ten overlay inputs and .gitignore.
  For each path compare git log --format=%ad --date=short 0.30..7b133f0
  with the file name after --. Recheck at every pin change. The
  [ABI adapter](https://github.com/arthexis/c-intercal/commit/7b133f0)
  dates to 2026-12-06. The [path map](https://github.com/arthexis/intercaller/commit/dab40f2)
  dates to 2026-12-24. The temporary translation units identify the adapter.
* The [BrowserCC recipe and notices](https://github.com/arthexis/intercaller/tree/01e2c4be8ea25c809281738f1f45aa5ae5503ef0/wasm)
  date to 2026-12-22. For an independent compiler build, use that exact
  historical tree and wasm/rebuild_browsercc.sh with an empty output path
  and the pinned Emscripten SDK. Check the bundled recipe against the
  historical script first. Its inputs include LLVM 20.1.2, SDK 25 WASI
  archives and the unmodified MIT driver. Compare every dist hash against
  browsercc/PROVENANCE.json. Restoring from a site reuses these six shipped
  files and does not independently build LLVM.

## Rights review before publication

Retain the GPL-2.0-or-later grants, notices, warranty disclaimer and license
access. Review [GPL section 2 and section 3](https://opensource.org/license/gpl-2.0)
for modification notices, interactive presentation and equivalent source
access. Keep the manual under GFDL 1.2 or later with its text. Bison and
ick-wrap permissions do not exempt libick.a. No user-linked executable
distribution is proposed. Preserve the original sources, generators and
installation scripts. Do not omit upstream copyrights or impose extra terms.

Keep MIT permissions for the driver and MIT options for Emscripten and
the WASI shim, plus all other notices. Preserve the exact LLVM exceptions,
legacy terms, WASI header notices, musl, TRE, BSD and Unicode credits.
A tool boundary alone does not decide compatibility. Review the actual
combined work, especially Apache-only portions, before distribution.
[Apache compatibility](https://www.apache.org/licenses/GPL-compatibility.html)
does not establish compatibility with GPLv2-only. If a GPLv3 route is
needed, verify all grants permit it and include the applicable texts and
obligations before publication. No change of license is made here.

## Proposed immutable channel after approval

Use a public arthexis/intercaller GitHub release tagged wasm-FULL_SHA.
Offer the paired ZIP, intercaller-wasm-source.tar.gz, site.sha256 and
sbom.cdx.json with a signed SHA256SUMS covering only those four files.
Never upload the workspace output wholesale. Do not include the original
candidate package or credentials. Preserve a second independent copy
under the same revision and test restoration. No standalone npm publish.
Never replace a version in place. For a static mirror keep the ZIP layout
intact, serving the root landing page, source and site under the same
versioned directory without authentication, fees or expiring CI links.
Before announcing availability, check both copies from a clean anonymous
session, verify the signed hashes, repeat RECOVERY.md, then compare every
site and SBOM byte. Retain corresponding source wherever binaries remain
available. Signoff and delivery validation remain distinct from local CI.
