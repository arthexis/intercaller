#!/bin/sh
set -eu
root=$(cd "$(dirname "$0")/.." && pwd)
work=${RUNNER_TEMP:?}
result=${INTERCALLER_RESULT:?}
rev=$(cat "$root/ci/native-compiler-revision")
"$root/ci/pinned-source.sh" https://github.com/arthexis/c-intercal.git "$rev" "$work/source" refs/tags/0.30:refs/tags/0.30
GIT_DIR="$work/source.git" "$work/source/ci/build.sh" "$work/build" > "$work/build.log" 2>&1 || { tail -c 8192 "$work/build.log" >&2; exit 1; }
python3 "$work/source/ci/syntax_metadata.py" "$work/build/candidate" >&2
key=$(printf '%s' "$rev" | sha256sum | cut -d' ' -f1)
release="$result/releases/$key"
"$root/ci/stage-native-toolchain.sh" "$work/build/candidate" "$release"
test -x "$release/usr/bin/ick"
"$root/ci/source-receipt.sh" "$work/source.git" "$result/evidence" ci/native-compiler-revision
printf '%s\n' "$release/bin/ick"
