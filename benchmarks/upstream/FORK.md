# Dedicated compiler repository proposal

Recommendation: separate compiler and runtime research into
arthexis/c-intercal (proposed name), a GPL-2.0-or-later derivative of
C-INTERCAL. Intercaller remains the interoperability, packaging,
agent tooling and cross-language benchmark project. No new repository
is created by this proposal.

## Provenance

Debian source: https://packages.debian.org/en/source/trixie/intercal
Use the pristine 0.30 release tarball, not the Debian-patched tree,
verified against the existing pinned archive SHA-256. Confirm current
upstream maintainer/repository before calling the new repository an
official GitHub fork. The Debian-listed homepage is
http://intercal.freeshell.org/; upstream VCS provenance is not yet verified.
Preserve upstream history if a canonical repository can be confirmed;
otherwise import pristine release with a provenance record and tag.
Preserve copyright, COPYING, and separate skeleton/manual license
terms; do not apply a blanket license to all bundled files.

## Independently reviewable patch series

1. Pristine upstream import/tag (or verified upstream history).
2. Modern build compatibility, if needed, separate from optimization.
3. Bounded scalar stash cache (existing isolated patch).
4. Binary SELECT candidate: convert benchmark wrapper to an actual
   runtime patch and review density/base/architecture behavior.
5. Initial -N admission/codegen for 1009/1010 (existing patch).
6. Expanded arithmetic (second patch; review register and error effects).
7. Regression harness, CI and documentation, keeping benchmarks
   separately reproducible against an unmodified build.

Do not combine the above into one opaque compiler change. Run upstream
regresscheck plus local differential contracts on ARM64 and x86-64.
Build stock and candidate with matching flags, test normal/default mode
without -N, review stack-depth bounds, resource failure behavior,
license/provenance, and actual syslib identity handling. Fix or document
32-bit overflow-register inconsistency as a separate upstream issue,
not a silent language behavior change. Keep -N experimental and opt-in.
Use source-only review PRs; no deployment, package promotion or compiler
replacement until separately authorized.

Intercaller should eventually consume an immutable compiler revision
and verified source hash, rather than maintain a divergent embedded
compiler. Existing package/toolchain paths stay unchanged in this increment.
