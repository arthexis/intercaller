#!/bin/sh
# Verify ordinary local labels and both upstream libraries on the migrated namespace.
set -eu
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
cat > local.i <<'EOF'
DO .1 <- #1
PLEASE DO (4800) NEXT
DO READ OUT .1
DO GIVE UP
(4800) PLEASE DO .1 <- #42
DO RESUME #1
EOF
cat > system.i <<'EOF'
DO .1 <- #2
PLEASE DO .2 <- #3
DO (1000) NEXT
DO READ OUT .3
DO GIVE UP
EOF
cat > floating.i <<'EOF'
DO :1 <- #1
PLEASE DO (5060) NEXT
DO :1 <- :2
DO (5000) NEXT
DO :1 <- :3
PLEASE DO (5070) NEXT
DO READ OUT :2
DO GIVE UP
EOF
for name in local system; do
    ick -b "$name.i"
    "./$name" +wimpmode > "$name.out"
done
printf '42\n' | diff - local.out
printf '5\n' | diff - system.out
# The float library generates a large translation unit; use O0 to avoid
# spending several minutes optimizing a compatibility test on small ARM nodes.
# The normal compiler still performs library selection and C generation.
include=${INTERCALLER_TEST_ICK_INCLUDE:-}
lib=${INTERCALLER_TEST_ICK_LIB:-}
if [ -z "$include" ] || [ -z "$lib" ]; then
    files=$(dpkg -L intercal)
    include=$(dirname "$(printf '%s\n' "$files" | grep '/abcess.h$' | head -1)")
    lib=$(dirname "$(printf '%s\n' "$files" | grep '/libick.a$' | head -1)")
fi
test -f "$include/abcess.h"
test -f "$lib/libick.a"
ick -b -c floating.i
cc -O0 -I"$include" floating.c -L"$lib" -lick -o floating
./floating +wimpmode > floating.out
printf '2\n' | diff - floating.out
