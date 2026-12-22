#!/usr/bin/env bash
# Build an unpublished candidate from reviewed source. No npm publish or deployment.
set -euo pipefail
umask 022
root="$(cd "$(dirname "$0")/.." && pwd)"
out="$(realpath -m "$1")"
sdk="$(realpath "$2")"
jobs="${BROWSERCC_JOBS:-2}"
[[ "$jobs" =~ ^[1-8]$ ]]
[[ ! -e "$out" ]]
mkdir -p "$out"
build="$out/build"
pkg="$out/package"
mkdir "$build" "$pkg" "$pkg/dist" "$pkg/notices"
browsercc=86168bacf0fe7c662e3e65a2e3006ceb159cd0dc
llvm=58df0ef89dd64126512e4ee27b4ac3fd8ddf6247
emsdk=c0bb220cb6e6f4e0fabb6f6db9efd53390ef5e56
emscripten=4.0.23
wasi=d09c62c18efcddffe4b2fdd8c5830109cc8e36130cdbc9acdc0bd1b204c942bb
builtins=13aca55665321200b9659b292615adf5110ace9e891ab94511badd970553ca18

[[ "$(git -C "$sdk" rev-parse HEAD)" == "$emsdk" ]]
# Activate the supplied SDK, never "latest".
# shellcheck disable=SC1091
source "$sdk/emsdk_env.sh"
emcc --version | tee "$out/emcc-version.txt"
grep -Eq '(^|[^0-9])4\.0\.23([^0-9]|$)' "$out/emcc-version.txt"
python3 - "$sdk" <<'PY'
import json, pathlib, sys
p=pathlib.Path(sys.argv[1])/"emscripten-releases-tags.json"
assert json.loads(p.read_text())["releases"]["4.0.23"]=="aaa43392544d695232b70eda706d751f18980c2a"
PY

git clone --quiet https://github.com/BertalanD/browsercc.git "$build/browsercc"
git -C "$build/browsercc" checkout --quiet --detach "$browsercc"
[[ "$(git -C "$build/browsercc" rev-parse HEAD)" == "$browsercc" ]]
git clone --quiet --depth 1 --branch llvmorg-20.1.2 https://github.com/llvm/llvm-project.git "$build/llvm-project"
[[ "$(git -C "$build/llvm-project" rev-parse HEAD)" == "$llvm" ]]
export SOURCE_DATE_EPOCH="$(git -C "$build/browsercc" show -s --format=%ct "$browsercc")"
export LC_ALL=C TZ=UTC
cd "$build"
# Upstream BrowserCC build settings, with two changes: fixed revisions and
# explicit source/build prefix maps to avoid embedding local path names.
emcmake cmake -S llvm-project/llvm -B llvm-project/build -G Ninja \
  -DCMAKE_BUILD_TYPE=MinSizeRel \
  "-DCMAKE_C_FLAGS=-msimd128 -mbulk-memory -ffile-prefix-map=$build=/browsercc" \
  "-DCMAKE_CXX_FLAGS=-msimd128 -mbulk-memory -ffile-prefix-map=$build=/browsercc" \
  '-DCMAKE_EXE_LINKER_FLAGS=-s NO_INVOKE_RUN -s EXIT_RUNTIME -s STACK_SIZE=4194304 -s INITIAL_HEAP=134217728 -s ALLOW_MEMORY_GROWTH -s MODULARIZE -s EXPORT_ES6 -s MALLOC=dlmalloc -s EXPORTED_RUNTIME_METHODS=FS,callMain' \
  -DLLVM_ENABLE_PROJECTS='clang;lld' -DLLVM_HOST_TRIPLE=wasm32-unknown-emscripten \
  -DLLVM_DEFAULT_TARGET_TRIPLE=wasm32-unknown-wasi -DLLVM_TARGETS_TO_BUILD=WebAssembly \
  -DLLVM_ENABLE_THREADS=OFF -DLLVM_BUILD_TOOLS=OFF -DLLVM_INCLUDE_TESTS=OFF \
  -DCLANG_ENABLE_ARCMT=OFF -DCLANG_ENABLE_STATIC_ANALYZER=OFF
ninja -C llvm-project/build -j "$jobs" lld clang
cp llvm-project/build/bin/clang.js-20 "$pkg/dist/clang.js"
cp llvm-project/build/bin/{clang.wasm,lld.js,lld.wasm} "$pkg/dist"

# Verified official WASI archives. The source sysroot is not taken from npm.
curl -fLsS --retry 2 -o wasi-sysroot.tgz https://github.com/WebAssembly/wasi-sdk/releases/download/wasi-sdk-25/wasi-sysroot-25.0.tar.gz
curl -fLsS --retry 2 -o builtins.tgz https://github.com/WebAssembly/wasi-sdk/releases/download/wasi-sdk-25/libclang_rt.builtins-wasm32-wasi-25.0.tar.gz
printf '%s  wasi-sysroot.tgz\n%s  builtins.tgz\n' "$wasi" "$builtins" | sha256sum -c -
tar --no-same-owner -xzf wasi-sysroot.tgz
tar --no-same-owner -xzf builtins.tgz
mv wasi-sysroot-25.0 sysroot
(
 cd sysroot
 # Match BrowserCC 0.1.1's reduced WASI sysroot; keep ordinary base WASI.
 rm -r include/wasm32-wasi{-threads,p1,p1-threads,p2}
 rm -r lib/wasm32-wasi{-threads,p1,p1-threads,p2}
 rm -r lib/wasm32-wasi/llvm-lto lib/wasm32-wasi/*.so share/ VERSION
 mkdir -p include/c++ lib/clang/20/lib/wasm32-unknown-wasi
 mv include/wasm32-wasi/c++/v1/ include/c++/
 cp -r ../llvm-project/build/lib/clang/20/include lib/clang/20
 cp ../libclang_rt.builtins-wasm32-wasi-25.0/libclang_rt.builtins-wasm32.a lib/clang/20/lib/wasm32-unknown-wasi/libclang_rt.builtins.a
 # Retain the upstream shim text from the reviewed commit; no PCH is used.
 mkdir -p include/bits
 python3 - <<'PY'
from pathlib import Path
s=Path("../browsercc/build.sh").read_text()
start='cat <<EOF > include/bits/stdc++.h\n'
assert s.count(start)==1
Path("include/bits/stdc++.h").write_text(s.split(start)[1].split("\nEOF",1)[0]+"\n")
PY
 tar --format=gnu --sort=name --mtime="@$SOURCE_DATE_EPOCH" --owner=0 --group=0 --numeric-owner -cf "$pkg/dist/sysroot.tar" *
)
(cd browsercc; npm ci --ignore-scripts; npm run build:js)
cp browsercc/dist/{index.js,index.d.ts} "$pkg/dist"
cp browsercc/{LICENSE,README.md} "$pkg/"
for notice in "$root"/wasm/third_party_notices/*; do
  case "$(basename "$notice")" in PROVENANCE.md|c-intercal-COPYING.txt) continue;; esac
  cp "$notice" "$pkg/notices/"
done
cp "$sdk/upstream/emscripten/LICENSE" "$pkg/notices/emscripten-rebuilt.txt"
cp "$sdk/upstream/emscripten/AUTHORS" "$pkg/notices/emscripten-authors.txt"
git -C browsercc archive --format=tar.gz --prefix=browsercc/ "$browsercc" > "$pkg/browsercc-source.tar.gz"
cat > "$pkg/ARTHEXIS-NOTICES.md" <<'NOTICE'
# BrowserCC rebuild candidate

Derived from BrowserCC 0.1.1 by Daniel Bertalan, MIT license (LICENSE).
LLVM/Clang/LLD, Emscripten, and the WASI SDK and bundled library files
retain their own licenses; see notices/ and PROVENANCE.json. No claim of
relicensing those components is made. The original BrowserCC source and
the modified build recipe are included. This candidate does not include
C-INTERCAL, nor is it the original upstream BrowserCC release.
NOTICE
cp llvm-project/LICENSE.TXT "$pkg/notices/llvm-rebuilt.txt"
# Preserve the exact build recipe and source revisions alongside the package.
cp "$root/wasm/rebuild_browsercc.sh" "$pkg/"
cp "$out/emcc-version.txt" "$pkg/"
python3 - "$pkg" "$browsercc" "$llvm" "$emsdk" "$emscripten" "$wasi" "$builtins" <<'PY'
import hashlib,json,pathlib,sys
pkg=pathlib.Path(sys.argv[1])
_,_,browsercc,llvm,emsdk,emscripten,wasi,builtins=sys.argv
meta={"name":"@arthexis/browsercc","version":"0.1.1-arthexis.1","description":"Unpublished pinned BrowserCC rebuild candidate", "type":"module","main":"dist/index.js","license":"SEE LICENSE IN LICENSE", "files":["dist","notices","rebuild_browsercc.sh","emcc-version.txt","PROVENANCE.json","browsercc-source.tar.gz","ARTHEXIS-NOTICES.md"],"repository":{"type":"git","url":"https://github.com/arthexis/intercaller.git"}}
(pkg/"package.json").write_text(json.dumps(meta,indent=2)+"\n")
manifest={"browsercc_source":browsercc,"llvm_source":llvm,"emsdk_source":emsdk,"emscripten":emscripten,"emscripten_release":"aaa43392544d695232b70eda706d751f18980c2a","wasi_sdk":"25","wasi_sysroot_sha256":wasi,"wasi_builtins_sha256":builtins,"files":{p.relative_to(pkg).as_posix():{"sha256":hashlib.sha256(p.read_bytes()).hexdigest(),"bytes":p.stat().st_size} for p in sorted((pkg/"dist").iterdir()) if p.is_file()}}
(pkg/"PROVENANCE.json").write_text(json.dumps(manifest,indent=2)+"\n")
PY
# Validate the packaged C driver on the actual WASM modules before packing.
node --input-type=module - "$pkg" <<'JS'
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {pathToFileURL} from 'node:url';
import {WASI} from 'node:wasi';
const base=pathToFileURL(process.argv[2]+'/dist/');
globalThis.fetch=async url=>{const u=new URL(url,base);assert.equal(u.protocol,'file:');return new Response(await readFile(u))};
const {compile}=await import(new URL('index.js',base));
const source='int main(void){return 42;}';
const r=await compile({source,fileName:'test.c',flags:['--driver-mode=gcc','--target=wasm32-wasi','-std=gnu11','-O0']});
assert.ok(r.module,r.compileOutput);
const wasi=new WASI({version:'preview1',args:['test'],env:{},returnOnExit:true});
const instance=await WebAssembly.instantiate(r.module,wasi.getImportObject());
assert.equal(wasi.start(instance),42);
console.log('BrowserCC rebuilt C compiler, linker and WASI execution passed');
JS
(cd "$pkg"; npm pack --ignore-scripts --pack-destination "$out")
sha256sum "$out/"*.tgz > "$out/package.sha256"
# Packaging output remains local; there is intentionally no automatic publish.
