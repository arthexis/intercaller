#!/bin/bash
# Run under ci/workspace.py from the checkout root.
set -eo pipefail
: "${INTERCALLER_RESULT:?}"
mode=${1:-standard}
case "$mode" in
  standard|--bundle|--pair) revision=$(git rev-parse HEAD) ;;
  --recover)
    bundle=$(cd .. && pwd)
    revision=$(python3 -B -m wasm.source_bundle prepare)
    ;;
  *) echo "Usage: bash wasm/rehearse.sh [--bundle|--pair|--recover]" >&2; exit 2 ;;
esac
python3 wasm/stage_browsercc.py "${INTERCALLER_BROWSERCC:?provide the verified BrowserCC ZIP or TGZ}" \
  "$RUNNER_TEMP/site" "$INTERCALLER_RESULT/browsercc"
node wasm/worker_test.mjs
python3 -m venv --system-site-packages "$RUNNER_TEMP/venv"
"$RUNNER_TEMP/venv/bin/python" -m pip install --disable-pip-version-check --no-deps websockets==10.4
if [ "$mode" = --recover ]; then
  cp -R "$bundle/emsdk" "$RUNNER_TEMP/emsdk"
else
  ci/pinned-source.sh https://github.com/emscripten-core/emsdk.git c0bb220cb6e6f4e0fabb6f6db9efd53390ef5e56 "$RUNNER_TEMP/emsdk"
fi
"$RUNNER_TEMP/emsdk/emsdk" install 4.0.23
"$RUNNER_TEMP/emsdk/emsdk" activate 4.0.23
mkdir -p "$RUNNER_TEMP/packs"
(cd "$RUNNER_TEMP/packs"; npm pack --ignore-scripts @bjorn3/browser_wasi_shim@0.4.2)
wasm/stage.sh "$RUNNER_TEMP/site" "$RUNNER_TEMP/packs"
if [ "$mode" = --recover ]; then
  compiler="$bundle/c-intercal"
  sh -c "$(cat "$RUNNER_TEMP/native.sh")" "$compiler/ci/build.sh" "$RUNNER_TEMP/build" > "$RUNNER_TEMP/build.log" 2>&1 || { tail -c 8192 "$RUNNER_TEMP/build.log"; exit 1; }
else
  compiler="$RUNNER_TEMP/c-intercal"
  ci/pinned-source.sh https://github.com/arthexis/c-intercal.git "$(cat wasm/compiler-revision)" "$RUNNER_TEMP/c-intercal" refs/tags/0.30:refs/tags/0.30
  python3 -B wasm/changes.py "$compiler"
  GIT_DIR="$RUNNER_TEMP/c-intercal.git" "$RUNNER_TEMP/c-intercal/ci/build.sh" "$RUNNER_TEMP/build" > "$RUNNER_TEMP/build.log" 2>&1 || { tail -c 8192 "$RUNNER_TEMP/build.log"; exit 1; }
fi
source "$RUNNER_TEMP/emsdk/emsdk_env.sh"
# The ABI adapter compiles a temporary perpet.c. Keep its assertion
# diagnostics stable without altering the pinned source or the linked bytes.
recipe="$compiler/wasm/build.sh"
echo "234cb412472609591c1845bb31fcc6cec9d91714a4fe3186dcae890a05839cdf  $recipe" | sha256sum -c -
patch --batch --fuzz=0 -o "$RUNNER_TEMP/wasm-build.sh" "$recipe" < wasm/compiler-paths.patch
sh "$RUNNER_TEMP/wasm-build.sh" "$RUNNER_TEMP/build/candidate" "$RUNNER_TEMP/site/vendor/browsercc/sysroot.tar" "$RUNNER_TEMP/site"
# Check the original emitter before the browser runs or hashes are recorded.
emitter="$RUNNER_TEMP/site/ick.wasm"
grep -aFq -- '/intercaller/wasm/perpet.c' "$emitter"
if grep -aFq -- "$RUNNER_TEMP/" "$emitter"; then
  echo "Wasm emitter contains a private job path" >&2
  exit 1
fi
(cd "$RUNNER_TEMP/site" && sha256sum ick.wasm)
python3 -m wasm.sbom "$RUNNER_TEMP/site" "$revision"
python3 wasm/asset_sizes.py "$RUNNER_TEMP/site" | tee "$INTERCALLER_RESULT/wasm-sizes.json"
browser=$(command -v google-chrome || command -v chromium)
"$RUNNER_TEMP/venv/bin/python" wasm/browser_test.py "$RUNNER_TEMP/site" "$browser" | tee "$INTERCALLER_RESULT/wasm-browser.json"
python3 -m wasm.sbom --verify "$RUNNER_TEMP/site" "$revision"
cp "$RUNNER_TEMP/site/sbom.cdx.json" "$INTERCALLER_RESULT/"
if [ "$mode" = --recover ]; then
  mkdir "$INTERCALLER_RESULT/evidence"
else
  ci/source-receipt.sh "$RUNNER_TEMP/c-intercal.git" "$INTERCALLER_RESULT/evidence" wasm/compiler-revision
fi
cp -R "$RUNNER_TEMP/site/notices" "$INTERCALLER_RESULT/evidence/"
cp wasm/{source_bundle.py,RECOVERY.md,components.py,sbom.py,notices.sha256,rehearse.sh,stage_browsercc.py,compiler-paths.patch,stage.sh,build_static.py,worker.mjs,transport.js} "$INTERCALLER_RESULT/evidence/"
(cd "$RUNNER_TEMP/site" && find . -type f -print0 | sort -z | xargs -0 sha256sum) > "$INTERCALLER_RESULT/site.sha256"

if [ "$mode" = --bundle ] || [ "$mode" = --pair ]; then
  python3 -B -m wasm.source_bundle create
  (cd "$INTERCALLER_RESULT" && sha256sum intercaller-wasm-source.tar.gz site.sha256 sbom.cdx.json)
  if [ "$mode" = --pair ]; then
    python3 -B -m wasm.delivery pair "$RUNNER_TEMP/site" "$INTERCALLER_RESULT"
  fi
elif [ "$mode" = --recover ]; then
  cmp "$bundle/site.sha256" "$INTERCALLER_RESULT/site.sha256"
  cmp "$bundle/sbom.cdx.json" "$INTERCALLER_RESULT/sbom.cdx.json"
  (cd "$RUNNER_TEMP/site" && sha256sum --quiet -c "$bundle/site.sha256")
  python3 -B -m wasm.source_bundle verify
  echo "Recovery verified against the complete site inventory"
fi
