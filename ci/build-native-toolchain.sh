#!/bin/sh
# CI-only build of the reviewed fork revision; no system installation.
set -eu
root=$(cd "$(dirname "$0")/.." && pwd)
work=$(realpath "$1")
mkdir -p "$work"
rev=$(cat "$root/ci/native-compiler-revision")
git clone --quiet https://github.com/arthexis/c-intercal.git "$work/source"
git -C "$work/source" checkout --quiet --detach "$rev"
test "$(git -C "$work/source" rev-parse HEAD)" = "$rev"
"$work/source/ci/build.sh" "$work/build" > "$work/build.log" 2>&1 || { tail -80 "$work/build.log" >&2; exit 1; }
python3 "$work/source/ci/syntax_metadata.py" "$work/build/candidate" >&2
key=$(printf '%s' "$rev" | sha256sum | cut -d' ' -f1)
release="$work/releases/$key"
"$root/ci/stage-native-toolchain.sh" "$work/build/candidate" "$release"
printf '%s\n' "$release/bin/ick"
