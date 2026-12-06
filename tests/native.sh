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
# Direct bridge is opt-in, requires the same policy, and never falls back.
python3 "$root/intercaller.py" generate manifest.json --policy policy.json --persistent -o direct-bindings.c
cp identity.i direct.i
ick -b -e direct.i direct-bindings.c
test -x direct
python3 "$root/session_runtime.py" --persistent --manifest manifest.json --policy policy.json -- ./direct +wimpmode > direct.out
diff -u identity.expected direct.out
./direct +wimpmode > direct-unavailable.out
printf '0\n3\n0\n' > direct-unavailable.expected
diff -u direct-unavailable.expected direct-unavailable.out
python3 "$root/session_runtime.py" --manifest manifest.json --policy policy.json -- ./direct +wimpmode > direct-disabled.out
printf '0\n2\n0\n' > direct-denied.expected
diff -u direct-denied.expected direct-disabled.out
cp policy.json alternate-policy.json
python3 "$root/session_runtime.py" --persistent --manifest manifest.json --policy alternate-policy.json -- ./direct +wimpmode > direct-wrong.out
diff -u direct-denied.expected direct-wrong.out
cp policy.json restore-policy.json
cp deny.json policy.json
python3 "$root/session_runtime.py" --persistent --manifest manifest.json --policy policy.json -- ./direct +wimpmode > direct-revoked.out
diff -u direct-denied.expected direct-revoked.out
mv restore-policy.json policy.json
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

# Native cross-call session: fixture only, no real AgentOps executable.
mkdir session-fixture
cp "$root/tests/fixtures/session/agent" session-fixture/agent
chmod 700 session-fixture/agent
python3 - "$root" <<'PY'
import json,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
import intercaller as ic
a=json.loads((Path(sys.argv[1])/"examples/agentops-session.json").read_text())
for f in a["functions"]:
    f["transport"]["executable"]=str(Path("session-fixture/agent").resolve())
    f["transport"]["timeout_ms"]=1000
Path("session.json").write_text(json.dumps(a))
grants={str(f["label"]):ic.grant_for(f) for f in ic.registry(["session.json"])}
Path("session-policy.json").write_text(json.dumps({"version":1,"grants":grants}))
del grants["15114"]
Path("session-no-cancel.json").write_text(json.dumps({"version":1,"grants":grants}))
PY
python3 "$root/intercaller.py" generate session.json --policy session-policy.json -o session-bindings.c
cat > session-demo.i <<'EOF'
DO :1 <- #1
DO :8 <- #0
PLEASE DO .9 <- #99
DO .10 <- #99
DO :2 <- #0
DO (15110) NEXT
PLEASE READ OUT .9 + .10
DO :2 <- :8
DO (15110) NEXT
DO :1 <- :2
PLEASE DO (15112) NEXT
DO READ OUT :8 + .9
DO (15114) NEXT
DO READ OUT :8 + .9
PLEASE DO (15113) NEXT
DO READ OUT :8 + .9
DO (15115) NEXT
DO READ OUT :8 + .9
PLEASE DO (15112) NEXT
DO READ OUT :8 + .9
DO GIVE UP
EOF
ick -b -e session-demo.i session-bindings.c
python3 "$root/session_runtime.py" --manifest session.json --policy session-policy.json -- ./session-demo +wimpmode > session.out
printf '0\n0\n1\n0\n1\n0\n4\n0\n1\n0\n0\n1\n' > session.expected
diff -u session.expected session.out
python3 - <<'PY'
import json
from pathlib import Path
calls=[json.loads(x) for x in Path("session-fixture/session-calls.jsonl").read_text().splitlines()]
assert [c[1] for c in calls]==["extract","status","cancel","wait"],calls
tid=calls[0][calls[0].index("--task-id")+1]
assert len(tid)==32 and all(c[2]==tid for c in calls[1:]),calls
PY
# Adoption must never acquire cancel rights.
cat > session-adopt.i <<'EOF'
DO :1 <- #1
DO :8 <- #0
PLEASE DO .9 <- #99
DO .10 <- #99
DO (15111) NEXT
DO :1 <- :8
PLEASE DO (15114) NEXT
DO READ OUT :8 + .9
DO GIVE UP
EOF
ick -b -e session-adopt.i session-bindings.c
python3 "$root/session_runtime.py" --manifest session.json --policy session-policy.json -- ./session-adopt +wimpmode > session-adopt.out
diff -u denied.expected session-adopt.out || {
    printf '0\n2\n' > session-adopt.expected
    diff -u session-adopt.expected session-adopt.out
}
test "$(wc -l < session-fixture/session-calls.jsonl)" -eq 5
# A direct executable invocation has no session authority.
./session-adopt +wimpmode > session-direct.out
printf '0\n3\n' > session-direct.expected
# The subsequent cancel input is zero but no session exists; no backend invocation.
diff -u session-direct.expected session-direct.out
test "$(wc -l < session-fixture/session-calls.jsonl)" -eq 5

# Generic MCP native fixture. Discovery never grants or calls tools.
mkdir mcp-fixture
/usr/bin/python3 - "$root" <<'PY'
import json,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
import intercaller as ic
from mcp_stdio import lock
root=Path(sys.argv[1])
endpoint={"argv":["/usr/bin/python3",str(root/"tests/fixtures/mcp_server.py"),str(Path("mcp-fixture").resolve())],"timeout_ms":3000}
m=lock(endpoint,{"alpha":{"permission":"read","presets":{"1":{"value":41}}}})
base={"argument":{"register":":1","min":1,"max":4294967295},"result":":8","permission":"read"}
m["functions"] += [dict(base,name="project",label=16080,transport={"type":"mcp-resource","operation":"uint32","endpoint_sha256":ic.fingerprint(endpoint),"pointer":"/structuredContent/value"}),dict(base,name="release",label=16081,transport={"type":"mcp-resource","operation":"release"})]
Path("mcp.json").write_text(ic.canonical(m))
grants={str(f["label"]):ic.grant_for(f) for f in ic.registry(["mcp.json"])}
Path("mcp-policy.json").write_text(ic.canonical({"version":1,"grants":grants}))
PY
/usr/bin/python3 "$root/intercaller.py" generate mcp.json --policy mcp-policy.json -o mcp-bindings.c
cat > mcp-demo.i <<'EOF'
DO :1 <- #1
DO :8 <- #0
PLEASE DO .9 <- #99
DO .10 <- #99
DO :2 <- #0
DO (16000) NEXT
PLEASE READ OUT .9 + .10
DO :2 <- :8
DO :1 <- :2
PLEASE DO (16080) NEXT
DO READ OUT :8 + .9
DO (16081) NEXT
DO READ OUT :8 + .9
PLEASE DO (16080) NEXT
DO READ OUT :8 + .9
DO GIVE UP
EOF
ick -b -e mcp-demo.i mcp-bindings.c
/usr/bin/python3 "$root/session_runtime.py" --manifest mcp.json --policy mcp-policy.json -- ./mcp-demo +wimpmode > mcp.out
printf '0\n0\n42\n0\n1\n0\n0\n1\n' > mcp.expected
diff -u mcp.expected mcp.out
/usr/bin/python3 - <<'PY'
import json
from pathlib import Path
calls=[json.loads(x) for x in Path("mcp-fixture/calls.jsonl").read_text().splitlines()]
assert len([c for c in calls if c.get("method")=="tools/list"])==4,calls
assert [c["params"] for c in calls if c.get("method")=="tools/call"]==[{"name":"alpha","arguments":{"value":41}}],calls
PY
/usr/bin/python3 "$root/intercaller.py" generate mcp.json --policy mcp-policy.json --persistent -o mcp-direct-bindings.c
cp mcp-demo.i mcp-direct.i
ick -b -e mcp-direct.i mcp-direct-bindings.c
/usr/bin/python3 "$root/session_runtime.py" --persistent --manifest mcp.json --policy mcp-policy.json -- ./mcp-direct +wimpmode > mcp-direct.out
diff -u mcp.expected mcp-direct.out
printf 'drift\n' > mcp-fixture/mode
/usr/bin/python3 "$root/session_runtime.py" --manifest mcp.json --policy mcp-policy.json -- ./mcp-demo +wimpmode > mcp-drift.out
printf '5\n3\n0\n1\n0\n1\n0\n1\n' > mcp-drift.expected
diff -u mcp-drift.expected mcp-drift.out
cp deny.json mcp-policy.json
/usr/bin/python3 "$root/session_runtime.py" --manifest mcp.json --policy mcp-policy.json -- ./mcp-demo +wimpmode > mcp-denied.out
printf '2\n0\n0\n2\n0\n2\n0\n2\n' > mcp-denied.expected
diff -u mcp-denied.expected mcp-denied.out
/usr/bin/python3 - <<'PY'
import json
from pathlib import Path
calls=[json.loads(x) for x in Path("mcp-fixture/calls.jsonl").read_text().splitlines()]
assert len([c for c in calls if c.get("method")=="tools/call"])==2,calls
PY

/usr/bin/python3 "$root/tests/native_http.py"

/usr/bin/python3 "$root/tests/native_federation.py"
