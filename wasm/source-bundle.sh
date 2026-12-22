#!/bin/sh
# Assemble the source/build-material bundle for a separately built static IDE.
# Usage: wasm/source-bundle.sh <C-INTERCAL checkout> <verified 0.30 tarball> <new output directory>
# No binaries, credentials, local edits, .git directories or publication.
set -eu
root=$(cd "$(dirname "$0")/.." && pwd)
compiler=$(realpath "$1")
upstream=$(realpath "$2")
out=$(realpath -m "$3")
test ! -e "$out"
intercaller=$(git -C "$root" rev-parse HEAD)
revision=$(git -C "$root" show "$intercaller:wasm/compiler-revision")
test "$(git -C "$compiler" rev-parse "$revision^{commit}")" = "$revision"
test "$(sha256sum "$upstream" | cut -d' ' -f1)" = b38b62a61a3cb5b0d3ce9f2d09c97bd74796979d532615073025a7fff6be1715
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/src" "$out"
# Include exact tracked snapshots, not an arbitrary working tree or repo link.
git -C "$compiler" archive "$revision" | tar -xf - -C "$work/src" --transform='s,^,c-intercal/,'
git -C "$root" archive "$intercaller" | tar -xf - -C "$work/src" --transform='s,^,intercaller/,'
cp "$upstream" "$work/src/intercal_0.30.orig.tar.gz"
cat > "$work/src/BUILD-INPUTS.txt" <<EOF
Intercaller commit: $intercaller
C-INTERCAL commit: $revision
Upstream C-INTERCAL 0.30 archive SHA-256: b38b62a61a3cb5b0d3ce9f2d09c97bd74796979d532615073025a7fff6be1715

Source and build scripts: c-intercal/ci/build.sh, c-intercal/wasm/build.sh,
intercaller/wasm/stage.sh, intercaller/wasm/experimental-ci.yml and their dependencies.
Use git checkouts of the exact commits when the build script requires Git metadata;
the archive is their tracked source snapshot, including copyright and license notices.
The GPL-covered code retains its upstream license and applicable exceptions.
For the actual hosted build, record the output hashes, source archive hash, and
external toolchain versions together. This is an input bundle, not attestation
that any pre-existing binary was built from these inputs.
EOF
epoch=$(git -C "$root" show -s --format=%ct "$intercaller")
tar --sort=name --format=gnu --mtime="@$epoch" --owner=0 --group=0 --numeric-owner -C "$work/src" -cf "$work/source.tar" .
gzip -n -c "$work/source.tar" > "$out/intercaller-wasm-source.tar.gz"
(cd "$out"; sha256sum intercaller-wasm-source.tar.gz > SHA256SUMS)
