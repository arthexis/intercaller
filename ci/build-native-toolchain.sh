#!/bin/sh
# Local rehearsal. The destination must be new and is never activated.
set -eu
root=$(cd "$(dirname "$0")/.." && pwd)
dest=$(realpath -s "$1")
shift
python3 "$root/ci/workspace.py" --output "$dest" "$@" -- "$root/ci/native-job.sh" > /dev/null
printf '%s/releases/%s/bin/ick\n' "$dest" "$(printf '%s' "$(cat "$root/ci/native-compiler-revision")" | sha256sum | cut -d' ' -f1)"
