#!/bin/sh
# Bundle verified third-party assets; no package scripts or runtime CDN.
set -eu
out=$(realpath "$1")
packs=$(realpath "$2")
mkdir -p "$out/vendor/browsercc" "$out/vendor/wasi" "$out/notices"
verify() {
  expected=$1
  path=$2
  test "$(openssl dgst -sha512 -binary "$path" | base64 -w0)" = "$expected"
}
verify 'zKSm2b10XjqRBPkY67rS5FK+YgcXd5CH2GRVwyK2+f7EOQRmHR0IN2lQCvJZQfTytSFbwFmlIpZaxSMFcE+jxw==' "$packs/browsercc-0.1.1.tgz"
verify '/iHkCVUG3VbcbmEHn5iIUpIrh7a7WPiwZ3sHy4HZKZzBdSadwdddYDZAII2zBvQYV0Lfi8naZngPCN7WPHI/hA==' "$packs/bjorn3-browser_wasi_shim-0.4.2.tgz"
for file in index.js clang.js clang.wasm lld.js lld.wasm sysroot.tar; do
  tar -xOf "$packs/browsercc-0.1.1.tgz" "package/dist/$file" > "$out/vendor/browsercc/$file"
done
# browsercc's default API invokes clang++, even for .c input. Our verified
# package is fixed to C-only; patch the two driver instances explicitly.
python3 - "$out/vendor/browsercc/index.js" <<'PYCODE'
from pathlib import Path
import sys
p=Path(sys.argv[1])
s=p.read_text()
assert s.count('thisProgram: "clang++"') == 2
p.write_text(s.replace('thisProgram: "clang++"', 'thisProgram: "clang"'))
PYCODE
for file in debug fd fs_mem fs_opfs index strace wasi_defs wasi; do
  tar -xOf "$packs/bjorn3-browser_wasi_shim-0.4.2.tgz" "package/dist/$file.js" > "$out/vendor/wasi/$file.js"
done
tar -xOf "$packs/browsercc-0.1.1.tgz" package/LICENSE > "$out/notices/browsercc.txt"
for license in APACHE MIT; do
  tar -xOf "$packs/bjorn3-browser_wasi_shim-0.4.2.tgz" "package/LICENSE-$license" > "$out/notices/wasi-$license.txt"
done
cp "$(dirname "$0")"/third_party_notices/* "$out/notices/"
python3 "$(dirname "$0")/build_static.py" "$out"
