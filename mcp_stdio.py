"""Bounded MCP stdio transport and reviewed tool lockfiles (handshake-era MCP)."""
import argparse
import copy
import contextlib
import http.client
import os
from pathlib import Path
import re
import selectors
import signal
import subprocess
import time

import intercaller as ic

VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
MAX_LINE = 65536
MAX_BYTES = 262144
MAX_PAGES = 16
MAX_TOOLS = 512
MAX_MESSAGES = 128
TOOL_MIN, TOOL_MAX = ic.MCP_TOOL_RANGE
DIALECT = "https://json-schema.org/draft/2020-12/schema"

class ProtocolError(ValueError):
    pass

class AuthorizationError(ProtocolError):
    pass

def check(condition, message):
    if not condition:
        raise ProtocolError(message)

def validate_endpoint(endpoint):
    if type(endpoint) is dict and "url" in endpoint:
        from mcp_http import validate_http
        return validate_http(endpoint)
    ic.exact(endpoint, ("argv", "timeout_ms", "protocol") if "protocol" in endpoint else ("argv", "timeout_ms"))
    check(endpoint.get("protocol","2025-11-25") in ("2025-11-25","2026-07-28"), "invalid stdio protocol")
    argv = endpoint["argv"]
    check(type(argv) is list and 1 <= len(argv) <= 16, "invalid endpoint argv")
    check(all(type(a) is str and 0 < len(a) <= 512 and a.isascii()
              and all(32 <= ord(c) <= 126 for c in a) for a in argv), "invalid argv element")
    check(argv[0].startswith("/") and str(Path(argv[0])) == argv[0]
          and ".." not in Path(argv[0]).parts, "absolute executable required")
    check(type(endpoint["timeout_ms"]) is int and 1 <= endpoint["timeout_ms"] <= 5000,
          "invalid MCP deadline")

class Stdio:
    """Transport boundary: send/receive JSON messages with one total deadline."""
    def __init__(self, endpoint):
        validate_endpoint(endpoint)
        self.endpoint = endpoint
        self.deadline = time.monotonic() + endpoint["timeout_ms"]/1000
        self.proc = None
        self.buffer = bytearray()
        self.total = 0

    def __enter__(self):
        self.proc = subprocess.Popen(self.endpoint["argv"], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True,
            env={"PATH":"/usr/bin:/bin","LANG":"C","LC_ALL":"C"},
            cwd="/", close_fds=True, bufsize=0)
        os.set_blocking(self.proc.stdin.fileno(), False)
        os.set_blocking(self.proc.stdout.fileno(), False)
        return self

    def __exit__(self, *args):
        if self.proc is not None:
            # Kill the process group; no implicit retry after uncertain tool calls.
            try:
                os.killpg(self.proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            self.proc.stdin.close()
            self.proc.stdout.close()
            self.proc.wait()

    def ready(self, fd, event):
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("MCP deadline exceeded")
        with selectors.DefaultSelector() as sel:
            sel.register(fd,event)
            if not sel.select(remaining):
                raise TimeoutError("MCP deadline exceeded")

    def send(self, obj):
        data = ic.canonical(obj).encode("ascii") + b"\n"
        check(len(data) <= MAX_LINE, "outgoing MCP frame too large")
        fd = self.proc.stdin.fileno()
        view = memoryview(data)
        while view:
            self.ready(fd,selectors.EVENT_WRITE)
            try:
                n = os.write(fd,view)
            except BlockingIOError:
                continue
            check(n > 0, "MCP pipe closed")
            view = view[n:]

    def receive(self):
        fd = self.proc.stdout.fileno()
        while True:
            if time.monotonic() >= self.deadline:
                raise TimeoutError("MCP deadline exceeded")
            i = self.buffer.find(b"\n")
            if i >= 0:
                check(i < MAX_LINE, "MCP frame too large")
                line = bytes(self.buffer[:i])
                del self.buffer[:i+1]
                try:
                    return ic.parse(line)
                except (ValueError,UnicodeError,RecursionError) as exc:
                    raise ProtocolError("invalid MCP JSON") from exc
            check(len(self.buffer) < MAX_LINE, "MCP frame too large")
            self.ready(fd,selectors.EVENT_READ)
            try:
                data = os.read(fd,4096)
            except BlockingIOError:
                continue
            check(bool(data),"MCP stdout closed")
            self.total += len(data)
            check(self.total <= MAX_BYTES, "MCP output limit")
            self.buffer.extend(data)

class Client:
    def __init__(self, transport):
        self.transport = transport
        self.seq = 0
        self.messages = 0
        self.version = None
        self.changed = False
        self.modern = transport.endpoint.get("protocol") == "2026-07-28"

    def request(self, method, params):
        self.seq += 1
        rid = self.seq
        if self.modern:
            params=dict(params,_meta={"io.modelcontextprotocol/protocolVersion":"2026-07-28",
                "io.modelcontextprotocol/clientInfo":{"name":"intercaller","version":"0.1"},
                "io.modelcontextprotocol/clientCapabilities":{}})
        self.transport.send({"jsonrpc":"2.0","id":rid,"method":method,"params":params})
        while True:
            msg = self.transport.receive()
            self.messages += 1
            check(self.messages <= MAX_MESSAGES, "MCP message limit")
            check(type(msg) is dict and msg.get("jsonrpc") == "2.0", "invalid JSON-RPC")
            if "method" in msg:
                # No sampling, elicitation, roots or other reverse capabilities.
                if "id" in msg:
                    check(not self.modern, "reverse requests unsupported in stateless protocol")
                    check(type(msg["id"]) in (int,str), "invalid server request ID")
                    self.transport.send({"jsonrpc":"2.0","id":msg["id"],
                        "error":{"code":-32601,"message":"Client method not supported"}})
                else:
                    if msg["method"] == "notifications/tools/list_changed":
                        self.changed = True
                continue
            check(type(msg.get("id")) is int and msg["id"] == rid, "wrong response ID")
            check(("error" in msg) != ("result" in msg), "invalid response")
            check("error" not in msg, "MCP request error")
            check(type(msg["result"]) is dict, "expected MCP result object")
            check(msg["result"].get("resultType","complete" if not self.modern else None) == "complete",
                  "unsupported incomplete or extension result; no replay")
            return msg["result"]

    def initialize(self):
        if self.modern:
            result=self.request("server/discover",{})
            versions=result.get("supportedVersions")
            check(type(versions) is list and "2026-07-28" in versions,"unsupported modern version")
            caps=result.get("capabilities")
            check(type(caps) is dict and type(caps.get("tools")) is dict,"tools capability missing")
            self.version="2026-07-28"
            return
        result = self.request("initialize",{"protocolVersion":self.transport.endpoint.get("protocol",VERSIONS[0]),
            "capabilities":{},"clientInfo":{"name":"intercaller","version":"0.1"}})
        self.version = result.get("protocolVersion")
        check(self.version in VERSIONS, "unsupported protocol version")
        caps = result.get("capabilities")
        check(type(caps) is dict and type(caps.get("tools")) is dict, "tools capability missing")
        check(type(result.get("serverInfo")) is dict, "serverInfo missing")
        if hasattr(self.transport,"set_version"):
            self.transport.set_version(self.version)
        self.transport.send({"jsonrpc":"2.0","method":"notifications/initialized"})

    def list_tools(self):
        tools = {}
        seen = set()
        cursor = None
        self.changed = False
        for _ in range(MAX_PAGES):
            result = self.request("tools/list",{} if cursor is None else {"cursor":cursor})
            page = result.get("tools")
            check(type(page) is list,"invalid tools page")
            for item in page:
                check(type(item) is dict and type(item.get("name")) is str
                      and 0 < len(item["name"]) <= 128 and item["name"] not in tools,
                      "invalid or duplicate tool")
                tools[item["name"]] = item
                check(len(tools) <= MAX_TOOLS, "tool discovery limit")
            cursor = result.get("nextCursor")
            if cursor is None:
                check(not self.changed,"tool catalog changed during discovery")
                return tools
            check(type(cursor) is str and 0 < len(cursor) <= 1024 and cursor not in seen,
                  "invalid/repeated cursor")
            seen.add(cursor)
        raise ProtocolError("tool page limit")

    def call_tool(self, name, arguments):
        check(not self.changed,"tool catalog changed before call")
        return self.request("tools/call",{"name":name,"arguments":arguments})

def open_transport(endpoint):
    if "url" in endpoint:
        from mcp_http import Http
        return Http(endpoint)
    return Stdio(endpoint)

class EndpointPool:
    """Reuse legacy HTTP logical sessions within one INTERCAL execution only."""
    def __init__(self):
        self.sessions={}

    @contextlib.contextmanager
    def borrow(self,endpoint):
        if "url" not in endpoint or endpoint.get("protocol") == "2026-07-28":
            with open_transport(endpoint) as transport:
                client=Client(transport)
                client.initialize()
                yield client
            return
        from mcp_http import credential
        key=ic.fingerprint(endpoint)
        client=self.sessions.get(key)
        if client is not None and client.transport.token != credential(endpoint["credential_file"]):
            self.sessions.pop(key)
            client.transport.close()
            client=None
        if client is None:
            transport=open_transport(endpoint)
            try:
                transport.__enter__()
                client=Client(transport)
                client.initialize()
                self.sessions[key]=client
            except BaseException:
                transport.close()
                raise
        else:
            client.transport.reset()
            client.messages=0
        try:
            yield client
        except BaseException:
            self.sessions.pop(key,None)
            client.transport.close()
            raise

    def close(self):
        for client in self.sessions.values():
            client.transport.close()
        self.sessions.clear()

def bounded_pattern(pattern):
    """Conservative anchored ASCII regex subset; no groups, alternatives or unbounded repetition."""
    check(type(pattern) is str and len(pattern)<=256 and pattern.isascii()
          and pattern.startswith("^") and pattern.endswith("$"), "unsupported pattern")
    body=pattern[1:-1]
    token=re.compile(r"(?:\[[A-Za-z0-9_-]+\]|\\d|[A-Za-z0-9_:/ -])(?:\{([0-9]{1,4})(?:,([0-9]{1,4}))?\})?")
    pos=width=variable=0
    while pos<len(body):
        m=token.match(body,pos)
        check(m is not None,"unsupported pattern atom")
        low=int(m.group(1) or 1)
        high=int(m.group(2) or low)
        check(0<=low<=high<=4096,"unsupported pattern bound")
        variable+=int(low!=high)
        width+=high
        check(variable<=1 and width<=4096,"pattern complexity limit")
        pos=m.end()
    check(pos>0,"empty pattern")
    try:
        re.compile(pattern)
    except re.error as exc:
        raise ProtocolError("invalid pattern") from exc

def validator(schema):
    # No external schema fetches, even from untrusted server descriptors.
    from jsonschema import Draft202012Validator, validators, ValidationError
    check(type(schema) is dict and schema.get("type") == "object", "object schema required")
    check(schema.get("$schema",DIALECT) == DIALECT, "unsupported schema dialect")
    def walk(node, depth=0):
        check(depth <= 32,"schema depth limit")
        if type(node) is dict:
            for key,value in node.items():
                if key in ("$ref","$dynamicRef","$recursiveRef"):
                    # P4a disallows all references, including recursive/local ones.
                    raise ProtocolError("schema references not supported")
                if key in ("$schema","$id","$anchor","$dynamicAnchor"):
                    check(key == "$schema" and value == DIALECT,"unsupported schema scope")
                if key == "pattern":
                    bounded_pattern(value)
                if key == "patternProperties":
                    raise ProtocolError("patternProperties not supported")
                walk(value,depth+1)
        elif type(node) is list:
            for value in node:
                walk(value,depth+1)
    walk(schema)
    check(len(ic.canonical(schema)) <= 16384,"schema size limit")
    try:
        Draft202012Validator.check_schema(schema)
    except Exception as exc:
        raise ProtocolError("invalid JSON Schema") from exc
    def pattern_ascii(validator, pattern, instance, schema):
        if type(instance) is str and re.search(pattern,instance,re.ASCII) is None:
            yield ValidationError("string does not match bounded pattern")
    return validators.extend(Draft202012Validator,{"pattern":pattern_ascii})(schema)

def contract(tool):
    check(type(tool) is dict and type(tool.get("name")) is str
          and 0 < len(tool["name"]) <= 128,"invalid tool")
    input_schema = tool.get("inputSchema")
    validator(input_schema)
    output_schema = tool.get("outputSchema")
    if output_schema is not None:
        validator(output_schema)
    result={"name":tool["name"],"inputSchema":input_schema,"outputSchema":output_schema}
    # Lock server-declared authorization and intent metadata when present;
    # never infer a grant from it. Scope strings are opaque to this client.
    if "annotations" in tool:
        check(type(tool["annotations"]) is dict,"invalid tool annotations")
        result["annotations"]=tool["annotations"]
    meta=tool.get("_meta",{})
    check(type(meta) is dict,"invalid tool metadata")
    if "securitySchemes" in tool or "securitySchemes" in meta:
        schemes=tool.get("securitySchemes",meta.get("securitySchemes"))
        check(type(schemes) is list and len(schemes)<=16 and all(type(x) is dict for x in schemes),
              "invalid security schemes")
        check("securitySchemes" not in meta or ic.canonical(meta["securitySchemes"])==ic.canonical(schemes),
              "conflicting security declarations")
        result["securitySchemes"]=schemes
    check(len(ic.canonical(result))<=40000,"tool contract size limit")
    return result

def check_permission(c,permission):
    if permission=="read" and ("annotations" in c or "securitySchemes" in c):
        hints=c.get("annotations",{})
        check(hints.get("readOnlyHint") is True and hints.get("destructiveHint") is not True,
              "read grant requires explicit non-destructive read-only hint")

def validate_args(schema, arguments):
    check(type(arguments) is dict,"arguments must be an object")
    check(len(ic.canonical(arguments)) <= 16384,"arguments too large")
    check(validator(schema).is_valid(arguments),"arguments violate locked schema")

def validate_result(schema, result):
    check(type(result) is dict and type(result.get("content")) is list,
          "invalid tool result")
    check(type(result.get("isError",False)) is bool,"invalid tool error flag")
    check(not result.get("isError",False),"MCP tool reported error")
    if schema is not None:
        data = result.get("structuredContent")
        check(type(data) is dict and validator(schema).is_valid(data),
              "output violates locked schema")
    return result

def invoke(t, value, table, pool=None):
    # Presets allow arbitrary bounded JSON arguments, explicitly reviewed in the lock.
    args = t["presets"].get(str(value))
    if args is None:
        return ic.INVALID,0,0
    try:
        validate_args(t["contract"]["inputSchema"],args)
        # Reserve resource capacity before a potentially mutating request.
        handle = table.add("mcp_result",{"result":None})
    except (ValueError,TypeError,KeyError,RecursionError):
        return ic.INVALID,0,0
    try:
        owned = pool is None
        pool = pool or EndpointPool()
        with pool.borrow(t["endpoint"]) as client:
            tools = client.list_tools()
            name = t["contract"]["name"]
            check(name in tools and ic.canonical(contract(tools[name])) == ic.canonical(t["contract"]),
                  "locked tool schema drift")
            result = validate_result(t["contract"]["outputSchema"],client.call_tool(name,args))
        if owned:
            pool.close()
        table.replace(handle,"mcp_result",{"result":result,"tool":name,
            "endpoint":ic.fingerprint(t["endpoint"])})
        return ic.OK,handle,0
    except AuthorizationError:
        status = ic.DENIED
    except TimeoutError:
        status = ic.TIMEOUT
    except OSError:
        status = ic.UNAVAILABLE
    except (ValueError,TypeError,KeyError,RecursionError,http.client.HTTPException):
        status = ic.FAILED
    if owned:
        pool.close()
    table.entries.pop(handle,None)
    return status,0,3 if status == ic.FAILED else 0

def helper(t, value, table):
    if t["operation"] == "release":
        table.release(value,"mcp_result")
        return ic.OK,1,0
    entry = table.get(value,"mcp_result")
    check(entry["endpoint"] == t["endpoint_sha256"], "result endpoint mismatch")
    data = entry["result"]
    pointer = t["pointer"]
    for part in pointer.split("/")[1:]:
        key = part.replace("~1","/").replace("~0","~")
        if type(data) is dict:
            data = data[key]
        elif type(data) is list and re.fullmatch(r"0|[1-9][0-9]{0,8}",key):
            data = data[int(key)]
        else:
            raise ProtocolError("invalid JSON pointer")
    op=t["operation"]
    if op == "type":
        return ic.OK,{type(None):0,bool:1,int:2,float:3,str:4,list:5,dict:6}[type(data)],0
    if op == "length":
        check(type(data) in (str,list,dict),"length requires collection or string")
        return ic.OK,len(data),0
    if op == "parse_json":
        check(type(data) is str and len(data.encode("utf-8"))<=65536,"expected bounded JSON text")
        data=ic.parse(data)
        check(type(data) in (dict,list),"expected JSON object or array")
    if op in ("subtree","parse_json"):
        return ic.OK,table.add("mcp_result",{"result":data,"tool":entry["tool"],"endpoint":entry["endpoint"]}),0
    if type(data) is bool:
        data = int(data)
    check(ic.uint(data,4294967295),"projection is not uint32")
    return ic.OK,data,0

def lock(endpoint, selection, previous=None):
    """Manifest is the reviewed lockfile; retain old labels, never silently rebind."""
    validate_endpoint(endpoint)
    check(type(selection) is dict and 1 <= len(selection) <= TOOL_MAX-TOOL_MIN+1,
          "invalid explicit selection")
    old = {}
    if previous is not None:
        check(previous["provider"] == "mcp","not an MCP lock")
        for f in previous["functions"]:
            ic.validate_function(f, "mcp")
            t = f["transport"]
            if t["type"] in ("mcp-stdio","mcp-http"):
                check(t["endpoint"] == endpoint,"locked endpoint changed")
                old[t["contract"]["name"]] = f
        check(set(old) <= set(selection),"removing locked tools requires a new lock")
    with open_transport(endpoint) as transport:
        client = Client(transport)
        client.initialize()
        tools = client.list_tools()
    used = {f["label"] for f in old.values()}
    functions = []
    for name in sorted(selection):
        check(name in tools,"selected tool missing")
        selected = selection[name]
        ic.exact(selected,("permission","presets"))
        check(selected["permission"] in ("read","execute"),"permission must be reviewed")
        c = contract(tools[name])
        check_permission(c,selected["permission"])
        if name in old:
            label = old[name]["label"]
            check(ic.canonical(old[name]["transport"]["contract"]) == ic.canonical(c),"locked schema drift")
        else:
            label = next(i for i in range(TOOL_MIN,TOOL_MAX+1) if i not in used)
            used.add(label)
        f = {"name":"mcp_"+str(label),"label":label,
            "argument":{"register":":1","min":1,"max":4294967295},"result":":8",
            "permission":selected["permission"],
            "transport":{"type":"mcp-http" if "url" in endpoint else "mcp-stdio","endpoint":endpoint,"contract":c,
                         "presets":selected["presets"]}}
        ic.validate_function(f,"mcp")
        for args in selected["presets"].values():
            validate_args(c["inputSchema"],args)
        functions.append(f)
    if previous is not None:
        functions += [f for f in previous["functions"] if f["transport"]["type"] == "mcp-resource"]
    return {"version":1,"provider":"mcp","functions":sorted(functions,key=lambda f:f["label"])}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--endpoint",required=True,type=Path)
    parser.add_argument("--select",required=True,type=Path)
    parser.add_argument("--previous",type=Path)
    parser.add_argument("--output",required=True,type=Path)
    args=parser.parse_args()
    try:
        result=lock(ic.read_json(args.endpoint),ic.read_json(args.select),
                    ic.load(args.previous) if args.previous else None)
        # Discovery writes no grants; do not overwrite a prior reviewed lock.
        with args.output.open("x",encoding="utf-8") as stream:
            stream.write(ic.canonical(result)+"\n")
    except (OSError,ValueError,TypeError,KeyError,RecursionError,http.client.HTTPException):
        parser.exit(2,"MCP lock creation failed; check endpoint, credentials and schema\n")

if __name__=="__main__":
    main()
