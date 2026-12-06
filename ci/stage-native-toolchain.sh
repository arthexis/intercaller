#!/bin/sh
# Disposable test fixture only; never install or update current.
set -eu
tree=$(realpath "$1")
root=$2
mkdir -p "$root/bin" "$root/usr/bin" "$root/usr/lib" "$root/usr/include/ick-0.29" "$root/usr/share/ick-0.29"
cp "$tree/ick" "$root/usr/bin/ick"
cp "$tree"/libick*.a "$root/usr/lib/"
cp -L "$tree"/abcess.h "$tree"/ick_ec.h "$tree"/ick_bool.h "$tree"/ick_lose.h "$tree"/fiddle.h "$tree"/yuk.h "$root/usr/include/ick-0.29/"
cp -L "$tree"/ick-wrap.c "$tree"/pickwrap.c "$tree"/coopt.sh "$tree"/pit/lib/*.i "$root/usr/share/ick-0.29/"
cat > "$root/bin/ick" <<'EOF'
#!/bin/sh
set -eu
root=$(dirname "$(dirname "$(readlink -f -- "$0")")")
export ICKINCLUDEDIR="$root/usr/include/ick-0.29"
export ICKLIBDIR="$root/usr/lib"
export ICKSYSDIR="$root/usr/share/ick-0.29"
export ICKCSKELDIR="$root/usr/share/ick-0.29"
export CC=/usr/bin/gcc
exec "$root/usr/bin/ick" "$@"
EOF
chmod 755 "$root/bin/ick"
