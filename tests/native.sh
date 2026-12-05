#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cp "$root/examples/"*.i "$tmp/"
cd "$tmp"
python3 - "$root" <<'PY'
import sys,json,copy
from pathlib import Path
sys.path.insert(0,sys.argv[1])
import intercaller as ic
data=json.loads((Path(sys.argv[1])/"providers/demo.json").read_text())
f=copy.deepcopy(data["functions"][0])
f.update(name="cli_echo",label=5801,transport={"type":"cli","argv":["/usr/bin/printf","%s\\n","{value}"],"timeout_ms":1000})
data["functions"].append(f)
Path("manifest.json").write_text(json.dumps(data))
grants={str(f["label"]):ic.grant_for(f) for f in ic.registry(["manifest.json"])}
Path("policy.json").write_text(json.dumps({"version":1,"grants":grants}))
Path("deny.json").write_text(json.dumps({"version":1,"grants":{}}))
PY
python3 "$root/intercaller.py" generate manifest.json --policy policy.json -o bindings.c
sed 's/(5800)/(5801)/' identity.i > cli.i
for name in identity invalid cli; do
    ick -b -e "$name.i" bindings.c
    "./$name" +wimpmode > "$name.out"
done
printf '42\n0\n0\n' > identity.expected
printf '0\n1\n0\n' > invalid.expected
diff -u identity.expected identity.out
diff -u invalid.expected invalid.out
diff -u identity.expected cli.out
cp deny.json policy.json
./cli +wimpmode > denied.out
printf '0\n2\n0\n' > denied.expected
diff -u denied.expected denied.out
