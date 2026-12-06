"""Strict scalar provider ABI, dispatcher, and native binding generator."""
import argparse
import hashlib
import json
import os
import pwd
import re
import selectors
import signal
import subprocess
import sys
import time
from pathlib import Path

NAME = re.compile(r"[a-z][a-z0-9_-]{0,47}\Z")
REGISTER = re.compile(r"[.:][1-8]\Z")
EXTENSION_RANGE = (4000, 4999)
MCP_TOOL_RANGE = (4900, 4979)
MCP_RESOURCE_RANGE = (4980, 4999)
RANGES = {"lcd-sound": (4000, 4099), "agentops": (4100, 4199), "demo": (4800, 4899), "mcp": (4900, 4999)}
OK, INVALID, DENIED, UNAVAILABLE, TIMEOUT, FAILED = range(6)
MAX_OUTPUT = 4096
SOUNDS = frozenset(('attention','busy','critical','email','error','noise','notice','ok','undervoltage','warning'))

def require(condition, message):
    if not condition:
        raise ValueError(message)

def exact(obj, keys):
    require(type(obj) is dict and set(obj) == set(keys), "unexpected/missing keys")

def uint(value, maximum):
    return type(value) is int and 0 <= value <= maximum

def unique(pairs):
    obj = {}
    for k, v in pairs:
        require(k not in obj, "duplicate JSON key")
        obj[k] = v
    return obj

def parse(raw):
    return json.loads(raw, object_pairs_hook=unique,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError("nonfinite JSON")))

def read_json(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(262145)
    require(len(raw) <= 262144, "configuration exceeds limit")
    return parse(raw)

def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)

def fingerprint(f):
    return hashlib.sha256(canonical(f).encode("ascii")).hexdigest()

def validate_function(f, provider):
    exact(f, ("name", "label", "argument", "result", "permission", "transport"))
    require(type(provider) is str and provider in RANGES, "unknown provider")
    low, high = RANGES[provider]
    require(type(f["name"]) is str and NAME.fullmatch(f["name"]), "invalid name")
    require(type(f["label"]) is int and low <= f["label"] <= high, "invalid label")
    arg = f["argument"]
    exact(arg, ("register", "min", "max"))
    reg = arg["register"]
    require(type(reg) is str and REGISTER.fullmatch(reg), "invalid input register")
    limit = 65535 if reg[0] == "." else 4294967295
    require(uint(arg["min"], limit) and uint(arg["max"], limit)
            and arg["min"] <= arg["max"], "invalid argument bounds")
    result = f["result"]
    require(type(result) is str and REGISTER.fullmatch(result)
            and result[0] == reg[0] and result != reg, "invalid result register")
    require(f["permission"] in ("read", "execute"), "invalid permission")
    t = f["transport"]
    require(type(t) is dict, "invalid transport")
    if t.get("type") == "mock":
        exact(t, ("type", "operation"))
        require(t["operation"] == "identity" and f["permission"] == "read", "invalid mock")
    elif t.get("type") == "cli":
        exact(t, ("type", "argv", "timeout_ms"))
        argv = t["argv"]
        require(type(argv) is list and 1 <= len(argv) <= 16, "invalid argv")
        require(all(type(a) is str and 0 < len(a) <= 512 and a.isascii()
                    and all(32 <= ord(c) <= 126 for c in a) for a in argv), "invalid argv element")
        require(argv[0].startswith("/") and "{" not in argv[0] and "}" not in argv[0],
                "absolute executable required")
        require(all(a == "{value}" or ("{" not in a and "}" not in a) for a in argv[1:]),
                "placeholder must be a complete argv element")
        require(type(t["timeout_ms"]) is int and 1 <= t["timeout_ms"] <= 5000, "invalid deadline")
    elif t.get("type") == "lcd-sound":
        validate_lcd(f, provider)
    elif t.get("type") == "agentops":
        validate_agentops(f, provider)
    elif t.get("type") == "agentops-session":
        validate_session(f, provider)
    elif t.get("type") in ("mcp-stdio", "mcp-http", "mcp-resource"):
        validate_mcp(f, provider)
    else:
        raise ValueError("unsupported transport")
    return f

def validate_mcp(f, provider):
    from mcp_stdio import validate_endpoint, contract, validate_args, check_permission
    t = f["transport"]
    require(provider == "mcp" and f["argument"]["register"] == ":1"
            and f["result"] == ":8" and f["argument"]["min"] >= 1, "MCP ABI requires :1/:8")
    if t["type"] in ("mcp-stdio","mcp-http"):
        exact(t, ("type","endpoint","contract","presets"))
        require(MCP_TOOL_RANGE[0] <= f["label"] <= MCP_TOOL_RANGE[1], "invalid MCP tool label")
        validate_endpoint(t["endpoint"])
        require(("url" in t["endpoint"]) == (t["type"] == "mcp-http"), "MCP transport mismatch")
        require(canonical(contract(t["contract"])) == canonical(t["contract"]), "invalid locked contract")
        check_permission(t["contract"],f["permission"])
        p = t["presets"]
        require(type(p) is dict and 1 <= len(p) <= 32, "invalid MCP presets")
        for key,args in p.items():
            require(re.fullmatch(r"[1-9][0-9]{0,9}",key)
                    and f["argument"]["min"] <= int(key) <= f["argument"]["max"], "invalid preset ID")
            validate_args(t["contract"]["inputSchema"],args)
    else:
        require(MCP_RESOURCE_RANGE[0] <= f["label"] <= MCP_RESOURCE_RANGE[1] and f["permission"] == "read", "invalid MCP resource label")
        if t.get("operation") == "release":
            exact(t,("type","operation"))
        else:
            exact(t,("type","operation","endpoint_sha256","pointer"))
            require(t["operation"] in ("uint32","type","length","subtree","parse_json") and type(t["endpoint_sha256"]) is str
                    and re.fullmatch(r"[0-9a-f]{64}",t["endpoint_sha256"]), "invalid resource projection")
            p=t["pointer"]
            require(type(p) is str and len(p) <= 256 and re.fullmatch(r"(?:/(?:[^~/]|~[01]|/)*)?",p),
                    "invalid JSON pointer")

def validate_lcd(f, provider):
    t = f["transport"]
    exact(t, ("type", "executable", "operation", "presets", "timeout_ms"))
    require(provider == "lcd-sound" and f["permission"] == "execute", "LCD execute grant required")
    exe = t["executable"]
    require(type(exe) is str and len(exe) <= 512 and re.fullmatch(r"/[A-Za-z0-9_./-]+", exe)
            and Path(exe).name == "gway-lcd-sound", "expected absolute managed dispatcher path")
    require(type(t["timeout_ms"]) is int and 1 <= t["timeout_ms"] <= 5000, "invalid deadline")
    op, presets = t["operation"], t["presets"]
    require(op in ("named", "publish", "sequence"), "invalid LCD operation")
    require(type(presets) is dict and 1 <= len(presets) <= 32, "invalid presets")
    for key, item in presets.items():
        require(re.fullmatch(r"(?:0|[1-9][0-9]{0,9})", key)
                and f["argument"]["min"] <= int(key) <= f["argument"]["max"], "invalid preset id")
        if op == "named":
            require(type(item) is str and item in SOUNDS, "unknown sound")
        elif op == "publish":
            exact(item, ("message_id", "lines", "ttl_seconds"))
            require(type(item["message_id"]) is str
                    and re.fullmatch(r"intercaller:[a-z0-9_-]{1,48}", item["message_id"]), "invalid owned message id")
            require(type(item["lines"]) is list and len(item["lines"]) == 2
                    and all(type(line) is str and len(line) <= 128
                            and all(32 <= ord(c) <= 126 for c in line) for line in item["lines"]), "invalid LCD lines")
            require(type(item["ttl_seconds"]) is int and 1 <= item["ttl_seconds"] <= 300, "invalid TTL")
        else:
            require(type(item) is list and 1 <= len(item) <= 12, "invalid sequence length")
            for note in item:
                require(type(note) is list and len(note) == 3, "invalid note")
                hz, duration, pause = note
                require(type(hz) is int and (hz == 0 or 80 <= hz <= 4000)
                        and type(duration) is int and 10 <= duration <= 400
                        and type(pause) is int and 0 <= pause <= 400, "invalid note values")
            # Keep the actual sequence within the scalar runtime's 5-second budget.
            require(sum(note[1] + note[2] for note in item) <= 3000, "sequence exceeds time budget")

def lcd_argv(t, value):
    item = t["presets"].get(str(value))
    if item is None:
        return None
    prefix = [t["executable"]]
    if t["operation"] == "named":
        return prefix + ["sound", "play", item]
    if t["operation"] == "publish":
        return prefix + ["lcd", "interactive", "publish", canonical(
            dict(item, priority="normal", dismissible=True))]
    return prefix + ["sound", "play", "--sequence", canonical({
        "format":"gway-piano-v1",
        "notes":[[hz, duration/1000, pause/1000] for hz,duration,pause in item]})]

def lcd_environment(executable):
    # Resolve the service account, never take HOME/PATH/force-local flags from callers.
    home = pwd.getpwuid(os.getuid()).pw_dir
    runtime = f"/run/user/{os.getuid()}"
    return {"HOME":home, "XDG_RUNTIME_DIR":runtime,
            "PATH":str(Path(executable).parent)+":/usr/local/bin:/usr/bin:/bin",
            "LANG":"C", "LC_ALL":"C"}

def dispatch_lcd(t, value):
    argv = lcd_argv(t, value)
    if argv is None:
        return INVALID, 0, 0
    try:
        env = lcd_environment(t["executable"])
    except (KeyError, OSError):
        return UNAVAILABLE, 0, 0
    return bounded_process(argv, t["timeout_ms"], env=env,
                           mode="broker" if t["operation"] == "publish" else "exit")

ADMISSION_PROJECTIONS = ("available", "active_count", "capacity", "nominal_free")
TASK_STATES = {"queued":1, "waiting_resources":1, "retry_backoff":1,
               "downloading":1, "verifying":1, "extracting":1, "publishing":1,
               "succeeded":2, "failed":3, "cancelled":4}

def validate_agentops(f, provider):
    t = f["transport"]
    require(provider == "agentops" and f["permission"] == "read", "AgentOps read grant required")
    require(t.get("operation") in ("admission", "task_status", "task_wait"), "invalid operation")
    if t["operation"] == "admission":
        exact(t, ("type", "executable", "operation", "projection", "timeout_ms"))
        require(t["projection"] in ADMISSION_PROJECTIONS, "invalid projection")
        require(f["argument"]["min"] == f["argument"]["max"] == 0, "admission argument must be zero")
    else:
        exact(t, ("type", "executable", "operation", "tasks", "timeout_ms"))
        tasks = t["tasks"]
        require(type(tasks) is dict and 1 <= len(tasks) <= 32, "invalid task aliases")
        for key, task_id in tasks.items():
            require(re.fullmatch(r"[1-9][0-9]{0,9}", key)
                    and f["argument"]["min"] <= int(key) <= f["argument"]["max"]
                    and type(task_id) is str and re.fullmatch(r"[0-9a-f]{32}", task_id),
                    "invalid task identity")
    exe = t["executable"]
    require(type(exe) is str and len(exe) <= 512
            and re.fullmatch(r"/[A-Za-z0-9_./-]+", exe)
            and Path(exe).name == "agent", "expected absolute AgentOps executable")
    require(type(t["timeout_ms"]) is int and 1 <= t["timeout_ms"] <= 5000, "invalid deadline")

def agentops_result(raw, code, command, projection=None, task_id=None, maximum=65535):
    try:
        envelope = parse(raw)
        require(type(envelope) is dict and type(envelope.get("schema_version")) is int
                and envelope["schema_version"] == 1 and envelope.get("command") == command,
                "wrong AgentOps envelope")
        data = envelope.get("data")
        require(type(data) is dict, "missing data")
        if command == "status":
            require(code == 0 and envelope.get("status") == "ok" and envelope.get("error") is None,
                    "status failure")
            adm = data.get("admission")
            require(type(adm) is dict, "missing admission")
            count, capacity, available = (adm.get(k) for k in ("active_count", "capacity", "available"))
            require(uint(count, 4294967295) and uint(capacity, 4294967295)
                    and type(available) is bool and (not available or count < capacity), "invalid admission")
            result = {"active_count":count, "capacity":capacity, "available":int(available),
                      "nominal_free":max(0,capacity-count)}[projection]
        else:
            require(data.get("task_id") == task_id, "wrong task identity")
            state = data.get("state")
            require(type(state) is str and state in TASK_STATES, "unknown task state")
            result = TASK_STATES[state]
            require((code == 0 and envelope.get("status") == "ok" and result in (1,2))
                    or (code == 1 and envelope.get("status") == "error" and result in (3,4)),
                    "receipt/exit mismatch")
            require(envelope.get("error") is None, "command error")
            require(command != "task wait" or result != 1, "wait did not finish")
        require(uint(result, maximum), "result out of range")
        return OK, result, 0
    except (ValueError, TypeError, KeyError, UnicodeError, RecursionError):
        return FAILED, 0, 3

def dispatch_agentops(t, value, maximum):
    exe, op = t["executable"], t["operation"]
    projection, task_id = None, None
    if op == "admission":
        command = "status"
        projection = t["projection"]
        argv = [exe, "status", "--json"]
    else:
        task_id = t["tasks"].get(str(value))
        if task_id is None:
            return INVALID, 0, 0
        action = "status" if op == "task_status" else "wait"
        command = "task " + action
        argv = [exe, "task", action, task_id, "--json"]
    try:
        env = lcd_environment(exe)
    except (KeyError, OSError):
        return UNAVAILABLE, 0, 0
    return bounded_process(argv, t["timeout_ms"], env=env,
        decoder=lambda raw, code: agentops_result(raw, code, command, projection, task_id, maximum))

def validate_session(f, provider):
    t = f["transport"]
    require(provider == "agentops" and f["argument"]["register"] == ":1"
            and f["result"] == ":8", "session uses :1 and :8")
    op = t.get("operation")
    require(op in ("submit", "adopt", "status", "wait", "cancel", "release"), "invalid session operation")
    require(f["permission"] == ("execute" if op in ("submit", "cancel") else "read"),
            "invalid session permission")
    base = ("type", "operation", "executable", "timeout_ms")
    exact(t, base + (("presets",) if op in ("submit", "adopt") else ()))
    exe = t["executable"]
    require(type(exe) is str and len(exe) <= 512
            and re.fullmatch(r"/[A-Za-z0-9_./-]+", exe)
            and Path(exe).name == "agent", "expected managed AgentOps executable")
    require(type(t["timeout_ms"]) is int and 1 <= t["timeout_ms"] <= 5000, "invalid deadline")
    require(f["argument"]["min"] >= 1, "zero session input prohibited")
    if op in ("submit", "adopt"):
        presets = t["presets"]
        require(type(presets) is dict and 1 <= len(presets) <= 32, "invalid presets")
        for key, item in presets.items():
            require(re.fullmatch(r"[1-9][0-9]{0,9}", key)
                    and f["argument"]["min"] <= int(key) <= f["argument"]["max"], "invalid preset ID")
            if op == "adopt":
                require(type(item) is str and re.fullmatch(r"[0-9a-f]{32}", item), "invalid task ID")
            else:
                exact(item, ("source", "target", "sha256"))
                for path in (item["source"], item["target"]):
                    require(type(path) is str and len(path) <= 512 and path.startswith("/")
                            and all(32 <= ord(c) <= 126 for c in path)
                            and str(Path(path)) == path and ".." not in Path(path).parts, "invalid path")
                require(item["source"] != item["target"], "source/target conflict")
                require(item["sha256"] is None or (type(item["sha256"]) is str
                        and re.fullmatch(r"[0-9a-f]{64}", item["sha256"])), "invalid archive digest")

def load(path):
    obj = read_json(path)
    exact(obj, ("version", "provider", "functions"))
    require(type(obj["version"]) is int and obj["version"] == 1, "unsupported version")
    provider = obj["provider"]
    require(type(provider) is str and provider in RANGES, "unknown provider")
    functions = obj["functions"]
    require(type(functions) is list and 1 <= len(functions) <= 100, "invalid function list")
    labels, names = set(), set()
    for f in functions:
        validate_function(f, provider)
        require(f["name"] not in names and f["label"] not in labels, "duplicate name/label")
        names.add(f["name"])
        labels.add(f["label"])
    return obj

def registry(paths, reserved=()):
    providers, labels, functions = set(), set(reserved), []
    for path in paths:
        manifest = load(path)
        name = manifest["provider"]
        require(name not in providers, "duplicate provider")
        providers.add(name)
        for f in manifest["functions"]:
            require(f["label"] not in labels, "duplicate/reserved label")
            labels.add(f["label"])
            functions.append(dict(f, provider=name))
    return sorted(functions, key=lambda f: f["label"])

def policy(path):
    obj = read_json(path)
    exact(obj, ("version", "grants"))
    require(type(obj["version"]) is int and obj["version"] == 1, "unsupported policy")
    grants = obj["grants"]
    require(type(grants) is dict and len(grants) <= 300, "invalid grants")
    for key, grant in grants.items():
        require(re.fullmatch(r"[1-9][0-9]{0,4}", key) and int(key) <= 65535, "invalid grant label")
        exact(grant, ("sha256", "permission"))
        require(type(grant["sha256"]) is str and re.fullmatch(r"[0-9a-f]{64}", grant["sha256"])
                and grant["permission"] in ("read", "execute"), "invalid grant")
    return grants

def grant_for(f):
    return {"sha256": fingerprint(f), "permission": f["permission"]}

def bounded_cli(t, value, maximum):
    argv = [str(value) if a == "{value}" else a for a in t["argv"]]
    return bounded_process(argv, t["timeout_ms"], maximum=maximum)

def bounded_process(argv, timeout_ms, maximum=65535, env=None, mode="scalar", decoder=None):
    deadline = time.monotonic() + timeout_ms / 1000
    try:
        proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, start_new_session=True,
                                env=env if env is not None else {"PATH": "/usr/bin:/bin", "LANG": "C", "LC_ALL": "C"},
                                cwd="/", close_fds=True)
    except OSError:
        return UNAVAILABLE, 0, 0
    output = bytearray()
    total = 0
    try:
        with selectors.DefaultSelector() as sel:
            sel.register(proc.stdout, selectors.EVENT_READ, True)
            sel.register(proc.stderr, selectors.EVENT_READ, False)
            while sel.get_map():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return TIMEOUT, 0, 0
                events = sel.select(remaining)
                for key, _ in events:
                    data = os.read(key.fd, min(4096, MAX_OUTPUT + 1 - total))
                    if not data:
                        sel.unregister(key.fileobj)
                        continue
                    total += len(data)
                    if total > MAX_OUTPUT:
                        return FAILED, 0, 1
                    if key.data:
                        output.extend(data)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return TIMEOUT, 0, 0
        try:
            code = proc.wait(timeout=remaining)
        except subprocess.TimeoutExpired:
            return TIMEOUT, 0, 0
        if decoder is not None:
            return decoder(bytes(output), code)
        if code:
            return FAILED, 0, 2
        if mode == "exit":
            # Successful CLI completion does not imply sound was audible (mute respected).
            return OK, 1, 0
        if mode == "broker":
            try:
                reply = parse(output)
                if type(reply) is dict and reply.get("ok") is True:
                    return OK, 1, 0
            except (ValueError, UnicodeError):
                pass
            return FAILED, 0, 3
        if not re.fullmatch(rb"(?:0|[1-9][0-9]{0,9})\n?", output):
            return FAILED, 0, 3
        result = int(output)
        if result > maximum:
            return FAILED, 0, 3
        return OK, result, 0
    finally:
        # Also remove descendants retaining pipes or running after parent exit.
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.stdout.close()
        proc.stderr.close()
        proc.wait()

def dispatch(f, value, grants):
    try:
        provider = f["provider"]
        validate_function({k: v for k, v in f.items() if k != "provider"}, provider)
    except (KeyError, ValueError, TypeError):
        return INVALID, 0, 0
    if grants.get(str(f["label"])) != grant_for(f):
        return DENIED, 0, 0
    arg = f["argument"]
    if type(value) is not int or not arg["min"] <= value <= arg["max"]:
        return INVALID, 0, 0
    t = f["transport"]
    if t["type"] == "mock":
        return OK, value, 0
    if t["type"] == "lcd-sound":
        return dispatch_lcd(t, value)
    if t["type"] == "agentops":
        return dispatch_agentops(t, value, 65535 if f["result"][0] == "." else 4294967295)
    if t["type"] in ("agentops-session","mcp-stdio","mcp-http","mcp-resource"):
        return UNAVAILABLE, 0, 0  # session transport requires private launcher
    return bounded_cli(t, value, 65535 if f["result"][0] == "." else 4294967295)

def c_string(s):
    require(s.isascii() and all(32 <= ord(c) <= 126 for c in s), "non-ASCII/control native path")
    return json.dumps(s)

def generate(functions, policy_path=None, runtime=None, python=None, persistent=False):
    policy_path = str(Path(policy_path or "policy.json").resolve())
    runtime = str(Path(runtime or __file__).resolve())
    python = str(Path(python or sys.executable).resolve())
    header = Path(__file__).with_name("native_bridge.h").read_text()
    if persistent:
        header += "\n" + Path(__file__).with_name("native_session.h").read_text()
    lines = ["/* Generated by intercaller; do not edit. */", header, "#include <ick_ec.h>", ""]
    for f in functions:
        arg = f["argument"]
        kind = "onespot" if arg["register"][0] == "." else "twospot"
        label = f["label"]
        r, out = int(arg["register"][1:]), int(f["result"][1:])
        maximum = 65535 if kind == "onespot" else 4294967295
        args = ", ".join(c_string(s) for s in (python, runtime, policy_path, canonical(f)))
        call = "ic_call"
        if persistent:
            args = ", ".join(c_string(s) for s in (canonical(policy_path), canonical(f)))
            call = "ic_session_call"
        lines += [
            f"ICK_EC_FUNC_START(intercaller_{label})", "{",
            f"    ick_linelabel({label});", "    {",
            f"        uint32_t value = ick_get{kind}({r});",
            "        uint32_t result = 0, status = 3, detail = 0;",
            f"        {call}({args}, value, &status, &result, &detail);",
            f"        if (result > {maximum}u) {{ status = 5; result = 0; detail = 3; }}",
            f"        ick_set{kind}({out}, status == 0 ? result : 0);",
            "        ick_setonespot(9, status);",
            "        ick_setonespot(10, detail);",
            "    }", "    ick_resume(1);", "}", "ICK_EC_FUNC_END", "",
        ]
    return "\n".join(lines)

def main():
    if len(sys.argv) == 5 and sys.argv[1] == "_invoke":
        try:
            f = parse(sys.argv[3])
            grants = policy(sys.argv[2])
            if f.get("transport", {}).get("type") in ("agentops-session","mcp-stdio","mcp-http","mcp-resource"):
                if grants.get(str(f["label"])) != grant_for(f):
                    result = DENIED, 0, 0
                else:
                    sys.path.insert(0, str(Path(__file__).resolve().parent))
                    from session_runtime import client_call
                    result = client_call(f, int(sys.argv[4]))
            else:
                result = dispatch(f, int(sys.argv[4]), grants)
        except (OSError, ValueError, TypeError):
            result = DENIED, 0, 0
        print(*result)
        return
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["validate", "generate", "fingerprints"])
    parser.add_argument("manifests", nargs="+")
    parser.add_argument("-o", "--output", type=Path)
    parser.add_argument("--policy", type=Path)
    parser.add_argument("--persistent", action="store_true", help="require private native session launcher")
    parser.add_argument("--reserved-label", type=int, action="append", default=[])
    args = parser.parse_args()
    try:
        functions = registry(args.manifests, args.reserved_label)
        if args.command == "generate":
            require(args.output is not None and args.policy is not None, "--output and --policy required")
            policy(args.policy)
            args.output.write_text(generate(functions, args.policy, persistent=args.persistent), encoding="utf-8")
        elif args.command == "fingerprints":
            print(json.dumps({str(f["label"]): grant_for(f) for f in functions}, indent=2))
        else:
            print(f"Validated {len(functions)} functions")
    except (OSError, ValueError) as error:
        parser.exit(2, f"intercaller: {error}\n")

if __name__ == "__main__":
    main()
