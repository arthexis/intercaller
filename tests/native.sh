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
f.update(name="cli_echo",label=15801,transport={"type":"cli","argv":["/usr/bin/printf","%s\\n","{value}"],"timeout_ms":1000})
data["functions"].append(f)
Path("manifest.json").write_text(json.dumps(data))
grants={str(f["label"]):ic.grant_for(f) for f in ic.registry(["manifest.json"])}
Path("policy.json").write_text(json.dumps({"version":1,"grants":grants}))
Path("deny.json").write_text(json.dumps({"version":1,"grants":{}}))
PY
python3 "$root/intercaller.py" generate manifest.json --policy policy.json -o bindings.c
sed 's/(15800)/(15801)/' identity.i > cli.i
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

# Separate binding units exercise 32-bit registers without referencing unallocated
# registers in the scalar 16-bit application.
cp "$root/tests/fixtures/gway-lcd-sound" "$tmp/gway-lcd-sound"
chmod 700 "$tmp/gway-lcd-sound"
python3 - "$root" <<'PY'
import sys,json,copy
from pathlib import Path
sys.path.insert(0,sys.argv[1])
import intercaller as ic
root=Path(sys.argv[1])
lcd=json.loads((root/"providers/lcd-sound.json").read_text())
for f in lcd["functions"]:
    f["transport"]["executable"]=str(Path("gway-lcd-sound").resolve())
Path("lcd.json").write_text(json.dumps(lcd))
wide=json.loads((root/"providers/demo.json").read_text())
f=wide["functions"][0]
f.update(name="identity32",label=15802,argument={"register":":1","min":0,"max":4294967295},result=":8")
cli=copy.deepcopy(f)
cli.update(name="cli32",label=15803,transport={"type":"cli","argv":["/usr/bin/printf","%s\\n","{value}"],"timeout_ms":1000})
wide["functions"].append(cli)
Path("wide.json").write_text(json.dumps(wide))
for name in ("lcd","wide"):
    grants={str(f["label"]):ic.grant_for(f) for f in ic.registry([name+".json"])}
    Path(name+"-policy.json").write_text(json.dumps({"version":1,"grants":grants}))
PY
python3 "$root/intercaller.py" generate lcd.json --policy lcd-policy.json -o lcd-bindings.c
for label in 15001 15002 15003; do
    sed -e 's/(15800)/('"$label"')/' -e 's/#42/#1/' identity.i > "lcd-$label.i"
    ick -b -e "lcd-$label.i" lcd-bindings.c
    "./lcd-$label" +wimpmode > "lcd-$label.out"
    printf '1\n0\n0\n' > lcd.expected
    diff -u lcd.expected "lcd-$label.out"
done
python3 - <<'PY'
import json
from pathlib import Path
calls=[json.loads(x) for x in Path("calls.jsonl").read_text().splitlines()]
assert len(calls)==3, calls
assert calls[0]==["sound","play","ok"], calls
assert calls[1][:3]==["lcd","interactive","publish"], calls
assert json.loads(calls[1][3])=={"message_id":"intercaller:ready","lines":["INTERCALLER","READY"],"ttl_seconds":15,"priority":"normal","dismissible":True}
assert calls[2][:3]==["sound","play","--sequence"], calls
assert json.loads(calls[2][3])=={"format":"gway-piano-v1","notes":[[440,.12,.03],[660,.12,0]]}
PY
cp deny.json lcd-policy.json
./lcd-15001 +wimpmode > lcd-denied.out
diff -u denied.expected lcd-denied.out
test "$(wc -l < calls.jsonl)" -eq 3
python3 "$root/intercaller.py" generate wide.json --policy wide-policy.json -o wide-bindings.c
for label in 15802 15803; do
    cat > "wide-$label.i" <<EOF
DO :1 <- #65535\$#65535
DO :8 <- #0
PLEASE DO .9 <- #99
DO .10 <- #99
DO ($label) NEXT
PLEASE READ OUT :8 + .9 + .10
DO GIVE UP
EOF
    ick -b -e "wide-$label.i" wide-bindings.c
    "./wide-$label" +wimpmode > "wide-$label.out"
    printf '4294967295\n0\n0\n' > wide.expected
    diff -u wide.expected "wide-$label.out"
done

# Real native calls against a fake AgentOps executable. Never use the real CLI.
cp "$root/tests/fixtures/agent" "$tmp/agent"
chmod 700 "$tmp/agent"
python3 - "$root" <<'PY'
import json,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
import intercaller as ic
root=Path(sys.argv[1])
a=json.loads((root/"providers/agentops.json").read_text())
a["functions"]+=json.loads((root/"examples/agentops-task-presets.json").read_text())["functions"]
for f in a["functions"]:
    f["transport"]["executable"]=str(Path("agent").resolve())
    f["transport"]["timeout_ms"]=1000
Path("agentops.json").write_text(json.dumps(a))
grants={str(f["label"]):ic.grant_for(f) for f in ic.registry(["agentops.json"])}
Path("agentops-policy.json").write_text(json.dumps({"version":1,"grants":grants}))
PY
python3 "$root/intercaller.py" generate agentops.json --policy agentops-policy.json -o agentops-bindings.c
for label in 15100 15101 15102 15103 15104 15105; do
    case "$label" in 15100|15101|15102|15103) arg=0;; *) arg=1;; esac
    sed -e 's/(15800)/('"$label"')/' -e 's/#42/#'"$arg"'/' identity.i > "agent-$label.i"
    ick -b -e "agent-$label.i" agentops-bindings.c
    "./agent-$label" +wimpmode > "agent-$label.out"
    case "$label" in 15100|15101) result=1;; 15102) result=3;; *) result=2;; esac
    printf '%s\n0\n0\n' "$result" > agent.expected
    diff -u agent.expected "agent-$label.out"
done
printf 'failed\n' > agent-mode
./agent-15104 +wimpmode > agent-failed.out
printf '3\n0\n0\n' > agent.expected
diff -u agent.expected agent-failed.out
printf 'cancelled\n' > agent-mode
./agent-15105 +wimpmode > agent-cancelled.out
printf '4\n0\n0\n' > agent.expected
diff -u agent.expected agent-cancelled.out
printf 'timeout\n' > agent-mode
./agent-15105 +wimpmode > agent-timeout.out
printf '0\n4\n0\n' > agent.expected
diff -u agent.expected agent-timeout.out
cp deny.json agentops-policy.json
./agent-15104 +wimpmode > agent-denied.out
diff -u denied.expected agent-denied.out
python3 - <<'PY'
import json
from pathlib import Path
calls=[json.loads(x) for x in Path("agent-calls.jsonl").read_text().splitlines()]
assert len(calls)==9,calls
assert calls[:4]==[["status","--json"]]*4,calls
assert all(c[:2] in (["task","status"],["task","wait"]) and c[2:]==["0"*32,"--json"] for c in calls[4:]),calls
PY
