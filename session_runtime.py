"""Private per-program resource runtime. Trusted same-UID code, not a sandbox."""
import argparse
import copy
import json
import os
import re
from pathlib import Path
import secrets
import socket
import subprocess
import time

import intercaller as ic

CHANNEL = "INTERCALLER_SESSION_FD"
MAX_PACKET = 65536
MAX_RESOURCES = 64
MAX_BYTES = 262144
MAX_ISSUED = 4096
TTL = 300

class ResourceTable:
    def __init__(self, clock=time.monotonic, token=lambda: secrets.randbits(32)):
        self.clock, self.token = clock, token
        self.entries, self.issued = {}, set()

    def prune(self):
        for handle, entry in list(self.entries.items()):
            if self.clock() >= entry["expires"]:
                del self.entries[handle]

    def add(self, kind, payload):
        self.prune()
        size = len(ic.canonical(payload).encode("ascii"))
        if (len(self.entries) >= MAX_RESOURCES or len(self.issued) >= MAX_ISSUED
                or size + sum(e["size"] for e in self.entries.values()) > MAX_BYTES):
            raise ValueError("resource capacity exceeded")
        for _ in range(128):
            handle = self.token()
            if ic.uint(handle, 4294967295) and handle and handle not in self.issued:
                break
        else:
            raise ValueError("handle allocation exhausted")
        self.issued.add(handle)
        self.entries[handle] = {"kind":kind, "payload":copy.deepcopy(payload),
                                "size":size, "expires":self.clock()+TTL}
        return handle

    def get(self, handle, kind):
        self.prune()
        entry = self.entries.get(handle)
        if entry is None or entry["kind"] != kind:
            raise ValueError("invalid or expired handle")
        return entry["payload"]

    def replace(self, handle, kind, payload):
        self.get(handle,kind)
        size = len(ic.canonical(payload).encode("ascii"))
        if size + sum(e["size"] for h,e in self.entries.items() if h != handle) > MAX_BYTES:
            raise ValueError("resource capacity exceeded")
        self.entries[handle]["payload"] = copy.deepcopy(payload)
        self.entries[handle]["size"] = size

    def release(self, handle, kind):
        self.get(handle, kind)
        del self.entries[handle]

def receipt(raw, code, command, task_id, spec=None):
    """Validate the authoritative public record, including failed/cancelled exit 1."""
    try:
        envelope = ic.parse(raw)
        ic.require(type(envelope) is dict and type(envelope.get("schema_version")) is int
                   and envelope["schema_version"] == 1 and envelope.get("command") == command
                   and envelope.get("error") is None, "invalid receipt envelope")
        data = envelope["data"]
        ic.require(type(data) is dict and data.get("task_id") == task_id, "identity mismatch")
        state = ic.TASK_STATES.get(data.get("state"))
        ic.require((code == 0 and envelope.get("status") == "ok" and state in (1,2))
                   or (code == 1 and envelope.get("status") == "error" and state in (3,4)),
                   "receipt/exit mismatch")
        if spec is not None:
            ic.require(data.get("operation") == "extract" and data.get("target") == spec["target"]
                       and "sha256" in data and data["sha256"] == spec["sha256"]
                       and data.get("extract") is True, "submission projection mismatch")
        ic.require(command != "task wait" or state != 1, "nonterminal wait")
        return ic.OK, state, 0
    except (ValueError, TypeError, KeyError, UnicodeError, RecursionError):
        return ic.FAILED, 0, 3

class Session:
    def __init__(self, functions, policy_path, table=None, identity=lambda: secrets.token_hex(16)):
        self.functions = {f["label"]:copy.deepcopy(f) for f in functions}
        self.policy_path = policy_path
        self.table = table if table is not None else ResourceTable()
        self.identity = identity
        self.submissions = {}
        self.task_ids = set()
        self.closed = False
        self.mcp_pool = None  # Load MCP dependencies only when needed.

    def close(self):
        self.closed = True
        if self.mcp_pool is not None:
            self.mcp_pool.close()
        self.table.entries.clear()

    def call(self, descriptor, value, persistent=False):
        if self.closed:
            return ic.UNAVAILABLE,0,0
        try:
            f = self.functions.get(descriptor["label"])
            ic.require(f is not None and f == descriptor, "descriptor not in launcher registry")
            if f["transport"]["type"] not in ("agentops-session","mcp-stdio","mcp-http","mcp-resource"):
                ic.require(persistent, "not a session function")
                try:
                    grants = ic.policy(self.policy_path)
                except (OSError, ValueError, TypeError):
                    return ic.DENIED,0,0
                return ic.dispatch(f, value, grants)
            grants = ic.policy(self.policy_path)
            if grants.get(str(f["label"])) != ic.grant_for(f):
                return ic.DENIED,0,0
            arg = f["argument"]
            ic.require(type(value) is int and arg["min"] <= value <= arg["max"], "invalid input")
            t = f["transport"]
            if t["type"] in ("mcp-stdio","mcp-http"):
                from mcp_stdio import EndpointPool, invoke
                if self.mcp_pool is None:
                    self.mcp_pool = EndpointPool()
                return invoke(t,value,self.table,self.mcp_pool)
            if t["type"] == "mcp-resource":
                from mcp_stdio import helper
                return helper(t,value,self.table)
            return self.agentops(f, value)
        except (ValueError, TypeError, KeyError, IndexError, RecursionError):
            return ic.INVALID,0,0
        except OSError:
            return ic.UNAVAILABLE,0,0

    def backend(self, t, action, task_id, spec=None):
        exe = t["executable"]
        if action == "extract":
            argv = [exe,"task","extract",spec["source"],"--target",spec["target"],
                    "--task-id",task_id,"--json"]
            if spec["sha256"] is not None:
                argv += ["--sha256",spec["sha256"]]
        else:
            argv = [exe,"task",action,task_id,"--json"]
        try:
            env = ic.lcd_environment(exe)
        except (OSError, KeyError):
            return ic.UNAVAILABLE,0,0
        return ic.bounded_process(argv,t["timeout_ms"],env=env,
            decoder=lambda raw,code:receipt(raw,code,"task "+action,task_id,spec))

    def agentops(self, f, value):
        t = f["transport"]
        op, exe = t["operation"], t["executable"]
        if op in ("submit","adopt"):
            item = t["presets"].get(str(value))
            if item is None:
                return ic.INVALID,0,0
            if op == "submit":
                # One immutable request per preset per session, even after release.
                key = (exe,ic.canonical(item))
                if key in self.submissions:
                    handle = self.submissions[key]
                    entry = self.table.get(handle,"task_receipt")
                    return ic.OK,handle,0 if entry["owned"] else 4
                if len(self.submissions) >= MAX_ISSUED:
                    return ic.INVALID,0,0
                task_id = self.identity()
                ic.require(type(task_id) is str and re.fullmatch(r"[0-9a-f]{32}",task_id)
                           and task_id not in self.task_ids,
                           "invalid generated identity")
                # Allocate before dispatch so an ambiguous result always has an ID to inspect.
                entry = {"endpoint":exe,"task_id":task_id,"spec":copy.deepcopy(item),
                         "digest":ic.fingerprint(item),"owned":False,"cancel_sent":False}
                handle = self.table.add("task_receipt",entry)
                self.submissions[key] = handle
                self.task_ids.add(task_id)
                entry = self.table.get(handle,"task_receipt")
                status,state,detail = self.backend(t,"extract",task_id,item)
                # Only a verified direct submission acknowledgement establishes ownership.
                # The public receipt omits source and digest; status reconciliation cannot.
                entry["owned"] = status == ic.OK
                return ic.OK,handle,0 if entry["owned"] else 4
            status,state,detail = self.backend(t,"status",item)
            if status != ic.OK:
                return status,0,detail
            return ic.OK,self.table.add("task_receipt",{"endpoint":exe,"task_id":item,
                "spec":None,"digest":None,"owned":False,"cancel_sent":False}),0
        entry = self.table.get(value,"task_receipt")
        if entry["endpoint"] != exe:
            return ic.DENIED,0,0
        if op == "release":
            self.table.release(value,"task_receipt")
            return ic.OK,1,0
        if op == "cancel":
            if not entry["owned"] or entry["cancel_sent"]:
                return ic.DENIED,0,0
            # No replay, including on ambiguous timeout; backend owns terminal transition.
            entry["cancel_sent"] = True
        return self.backend(t,op,entry["task_id"],entry["spec"])

def client_call(descriptor,value):
    try:
        fd = int(os.environ[CHANNEL])
        if fd < 3:
            return ic.UNAVAILABLE,0,0
        with socket.socket(fileno=os.dup(fd)) as sock:
            if sock.family != socket.AF_UNIX or sock.type != socket.SOCK_SEQPACKET:
                return ic.UNAVAILABLE,0,0
            sock.settimeout(7)
            nonce = secrets.token_hex(16)
            request = ic.canonical({"descriptor":descriptor,"value":value,"nonce":nonce}).encode("ascii")
            if len(request) > MAX_PACKET:
                return ic.INVALID,0,0
            sock.sendall(request)
            raw = sock.recv(256)
            response = ic.parse(raw)
            ic.exact(response,("nonce","result"))
            if response["nonce"] != nonce:
                return ic.UNAVAILABLE,0,0
            result = response["result"]
            if (type(result) is list and len(result)==3 and ic.uint(result[0],5)
                    and ic.uint(result[1],4294967295) and ic.uint(result[2],65535)):
                return tuple(result)
    except socket.timeout:
        return ic.TIMEOUT,0,0
    except (OSError,ValueError,KeyError,TypeError):
        pass
    return ic.UNAVAILABLE,0,0

def launch(functions, policy_path, argv, persistent=False):
    """A socketpair is inherited only by this execution. No public listener."""
    policy_path = Path(policy_path).resolve()
    session = Session(functions,policy_path)
    parent, child = socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET)
    proc = None
    try:
        parent.settimeout(.1)
        env = dict(os.environ)
        env[CHANNEL] = str(child.fileno())
        proc = subprocess.Popen(argv, env=env, pass_fds=(child.fileno(),))
        child.close()
        while proc.poll() is None:
            try:
                raw = parent.recv(MAX_PACKET+1)
            except socket.timeout:
                continue
            if not raw:
                break
            nonce = None
            try:
                ic.require(len(raw) <= MAX_PACKET,"oversized request")
                request = ic.parse(raw)
                direct = type(request) is dict and "policy" in request
                ic.exact(request,("descriptor","value","nonce","policy") if direct else ("descriptor","value","nonce"))
                nonce = request["nonce"]
                ic.require(type(nonce) is str and re.fullmatch(r"[0-9a-f]{32}",nonce), "invalid nonce")
                if direct and (not persistent or request["policy"] != str(policy_path)):
                    result = ic.DENIED,0,0
                else:
                    result = session.call(request["descriptor"],request["value"], persistent=direct)
            except (ValueError,TypeError,KeyError,RecursionError):
                result = ic.INVALID,0,0
            try:
                parent.sendall(ic.canonical({"nonce":nonce,"result":list(result)}).encode("ascii"))
            except (OSError,socket.timeout):
                break
        return proc.wait()
    finally:
        session.close()
        parent.close()
        child.close()
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--policy",required=True,type=Path)
    parser.add_argument("--persistent", action="store_true", help="allow native session calls")
    parser.add_argument("--manifest",required=True,action="append",type=Path)
    parser.add_argument("argv",nargs=argparse.REMAINDER)
    args=parser.parse_args()
    argv=args.argv[1:] if args.argv[:1]==["--"] else args.argv
    if not argv:
        parser.error("program required after --")
    try:
        ic.policy(args.policy)
        return launch(ic.registry(args.manifest),args.policy.resolve(),argv,persistent=args.persistent)
    except (OSError,ValueError) as error:
        parser.exit(2,f"intercaller session: {error}\n")

if __name__=="__main__":
    raise SystemExit(main())
