#!/bin/sh
set -eu
root=$(cd "$(dirname "$0")/.." && pwd)
dest=$2
mkdir "$dest"
git --git-dir="$1" archive --format=tar.gz -o "$dest/c-intercal.tar.gz" HEAD
mv "$RUNNER_TEMP/build/upstream.tar.gz" "$dest/upstream.tar.gz"
git -C "$root" rev-parse HEAD > "$dest/intercaller-revision"
cp "$root/$3" "$root/LICENSE" "$root/LICENSING.md" "$dest/"
mkdir "$dest/ci"
cp "$root"/ci/*.sh "$root/ci/workspace.py" "$root/ci/native-compiler-revision" "$dest/ci/"
