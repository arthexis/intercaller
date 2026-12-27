#!/bin/sh
# Bundle verified third-party assets; no package scripts or runtime CDN.
set -eu
out=$(realpath "$1")
packs=$(realpath "$2")
test -s "$out/vendor/browsercc/clang.wasm"
mkdir -p "$out/vendor/wasi" "$out/notices"
verify() {
  expected=$1
  path=$2
  test "$(openssl dgst -sha512 -binary "$path" | base64 -w0)" = "$expected"
}
verify '/iHkCVUG3VbcbmEHn5iIUpIrh7a7WPiwZ3sHy4HZKZzBdSadwdddYDZAII2zBvQYV0Lfi8naZngPCN7WPHI/hA==' "$packs/bjorn3-browser_wasi_shim-0.4.2.tgz"
for file in debug fd fs_mem fs_opfs index strace wasi_defs wasi; do
  tar -xOf "$packs/bjorn3-browser_wasi_shim-0.4.2.tgz" "package/dist/$file.js" > "$out/vendor/wasi/$file.js"
done
for license in APACHE MIT; do
  tar -xOf "$packs/bjorn3-browser_wasi_shim-0.4.2.tgz" "package/LICENSE-$license" > "$out/notices/wasi-$license.txt"
done
for notice in INTERCALLER.md llvm-support.txt musl-tre.txt; do
  cp "$(dirname "$0")/site_notices/$notice" "$out/notices/"
done
for notice in PROVENANCE.md c-intercal-COPYING.txt ick-wrap.txt bison-parser.txt; do
  cp "$(dirname "$0")/third_party_notices/$notice" "$out/notices/"
done
python3 "$(dirname "$0")/build_static.py" "$out"
