#!/bin/bash
# Export a pinned source snapshot without creating a working repository.
set -euo pipefail
url=$1 rev=$2 dest=$3
git init --quiet --bare "$dest.git"
git --git-dir="$dest.git" fetch -q --no-tags --depth=1 "$url" "$rev" "${@:4}"
test "$(git --git-dir="$dest.git" rev-parse "$rev^{commit}")" = "$rev"
git --git-dir="$dest.git" update-ref HEAD "$rev"
mkdir "$dest"
git --git-dir="$dest.git" archive HEAD | tar -xf - -C "$dest"
