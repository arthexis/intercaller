#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
python3 "$root/intercaller.py" generate "$root/providers/demo.json" -o "$tmp/bindings.c"
cp "$root/examples/"*.i "$tmp/"
cd "$tmp"
for name in identity invalid; do
    ick -b -e "$name.i" bindings.c
    "./$name" +wimpmode > "$name.out"
done
printf '42\n0\n0\n' > identity.expected
printf '0\n1\n0\n' > invalid.expected
diff -u identity.expected identity.out
diff -u invalid.expected invalid.out
