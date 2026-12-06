#!/usr/bin/python3
"""Synthetic MCP stdio server: no external services or mutations."""
import json
import sys
import time
from pathlib import Path

base=Path(sys.argv[1])
mode=(base/"mode").read_text().strip() if (base/"mode").exists() else "ok"
schema={"type":"object","properties":{"value":{"type":"integer","minimum":0,"maximum":100}},
        "required":["value"],"additionalProperties":False}
output={"type":"object","properties":{"value":{"type":"integer"}},"required":["value"],
        "additionalProperties":False}
if mode=="drift":
    schema["properties"]["value"]["maximum"]=99
tools=[{"name":"zeta","inputSchema":schema,"outputSchema":output},
       {"name":"alpha","inputSchema":schema,"outputSchema":output},
       {"name":"beta","inputSchema":schema,"outputSchema":output}]
if mode=="reverse":
    tools.reverse()
if mode=="duplicate":
    tools[1]=tools[0]
def send(msg):
    print(json.dumps(msg,separators=(",",":")),flush=True)
initialized=False
for line in sys.stdin:
    req=json.loads(line)
    method=req.get("method")
    with (base/"calls.jsonl").open("a") as f:
        f.write(json.dumps(req)+"\n")
    if method=="notifications/initialized":
        initialized=True
        continue
    rid=req["id"]
    if method=="server/discover" and mode=="modern":
        assert req["params"]["_meta"]["io.modelcontextprotocol/protocolVersion"]=="2026-07-28"
        result={"supportedVersions":["2026-07-28"],"capabilities":{"tools":{}}}
        initialized=True
    elif method=="initialize":
        result={"protocolVersion":"2025-06-18" if mode=="downgrade" else
            ("2099-01-01" if mode=="version" else "2025-11-25"),
            "capabilities":{"tools":{}},"serverInfo":{"name":"fixture","version":"1"}}
    elif not initialized:
        raise SystemExit(2)
    elif method=="tools/list":
        cursor=req["params"].get("cursor")
        if cursor is None:
            result={"tools":tools[:1],"nextCursor":"page2"}
        elif cursor=="page2":
            result={"tools":tools[1:]}
            if mode=="cursor":
                result["nextCursor"]="page2"
            if mode=="changed":
                send({"jsonrpc":"2.0","method":"notifications/tools/list_changed"})
        else:
            raise SystemExit(2)
    elif method=="tools/call":
        if mode=="timeout":
            time.sleep(10)
        value=req["params"]["arguments"]["value"]
        result={"content":[{"type":"text","text":str(value)}],"structuredContent":{"value":value+1}}
        if mode=="bad-output":
            result["structuredContent"]={"value":"bad"}
        if mode=="tool-error":
            result["isError"]=True
        if mode=="rpc-error":
            send({"jsonrpc":"2.0","id":rid,"error":{"code":-32603,"message":"fixture"}})
            continue
        if mode=="oversize":
            result["content"]=[{"type":"text","text":"x"*70000}]
    else:
        raise SystemExit(2)
    if mode=="modern":
        assert req["params"]["_meta"]["io.modelcontextprotocol/clientCapabilities"]=={}
        result["resultType"]="complete"
    send({"jsonrpc":"2.0","id":rid+1 if mode=="wrong-id" else rid,"result":result})
