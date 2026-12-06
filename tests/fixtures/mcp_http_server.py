#!/usr/bin/python3
"""Loopback-only synthetic MCP HTTP server. No external actions."""
import json
import sys
import time
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer

base=Path(sys.argv[1])
sessions=set()
version="2026-07-28"
schema={"type":"object","properties":{"value":{"type":"integer","minimum":0,"maximum":100}},
        "required":["value"],"additionalProperties":False}
output={"type":"object","properties":{"value":{"type":"integer"}},"required":["value"]}
counter=0
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass
    def reply(self,status=200,body=None,media="application/json",sid=None):
        raw=b"" if body is None else (body if isinstance(body,bytes) else json.dumps(body).encode())
        self.send_response(status)
        self.send_header("Content-Type",media)
        self.send_header("Content-Length",str(len(raw)))
        if sid:
            self.send_header("Mcp-Session-Id",sid)
        if status==302:
            self.send_header("Location","http://127.0.0.1:1/never")
        self.end_headers()
        try:
            self.wfile.write(raw)
        except (BrokenPipeError,ConnectionResetError):
            pass
    def record(self,method,req=None):
        with (base/"http-calls.jsonl").open("a") as f:
            f.write(json.dumps({"method":method,"rpc":req,"sid":self.headers.get("Mcp-Session-Id"),
                "version":self.headers.get("MCP-Protocol-Version"),"route":self.headers.get("Mcp-Method"),
                "name":self.headers.get("Mcp-Name"),"auth":self.headers.get("Authorization")=="Bearer fixture-token"})+"\n")
    def do_DELETE(self):
        self.record("DELETE")
        sessions.discard(self.headers.get("Mcp-Session-Id"))
        self.reply(204)
    def do_POST(self):
        global counter
        req=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.record("POST",req)
        mode=(base/"mode").read_text().strip() if (base/"mode").exists() else "ok"
        if self.headers.get("Authorization")!="Bearer fixture-token":
            self.reply(401);return
        if mode=="redirect":
            self.reply(302);return
        method=req["method"]
        params=req.get("params",{})
        sid=self.headers.get("Mcp-Session-Id")
        modern=self.headers.get("MCP-Protocol-Version")==version
        if modern:
            meta=params.get("_meta",{})
            if (sid or self.headers.get("Mcp-Method")!=method
                or meta.get("io.modelcontextprotocol/protocolVersion")!=version
                or meta.get("io.modelcontextprotocol/clientCapabilities")!={}
                or (method=="tools/call" and self.headers.get("Mcp-Name")!=params["name"])):
                self.reply(400);return
        if method=="initialize" and not modern:
            counter+=1
            sid="fixture-"+str(counter)
            sessions.add(sid)
            result={"protocolVersion":"2025-11-25","capabilities":{"tools":{}},
                    "serverInfo":{"name":"fixture","version":"1"}}
        elif method=="server/discover" and modern:
            result={"supportedVersions":[version],"capabilities":{"tools":{}}}
        elif not modern and (sid not in sessions or self.headers.get("MCP-Protocol-Version")!="2025-11-25"):
            self.reply(404);return
        elif method=="notifications/initialized" and not modern:
            self.reply(202);return
        elif method=="tools/list":
            s=json.loads(json.dumps(schema))
            if mode=="drift":
                s["properties"]["value"]["maximum"]=99
            tool=lambda name:{"name":name,"inputSchema":s,"outputSchema":output}
            result={"tools":[tool("alpha")],"nextCursor":"next"} if not params.get("cursor") else {"tools":[tool("zeta")]}
        elif method=="tools/call":
            if mode=="timeout":
                time.sleep(10)
            result={"content":[{"type":"text","text":"hello"}],"structuredContent":{"value":params["arguments"]["value"]+1,"items":[1,2]}}
            if mode=="mrtr":
                result={"resultType":"input_required","inputRequests":[]}
        else:
            self.reply(400);return
        if modern:
            result.setdefault("resultType","complete")
        body={"jsonrpc":"2.0","id":req["id"],"result":result}
        if mode=="sse" and method=="tools/call":
            note={"jsonrpc":"2.0","method":"notifications/progress","params":{}}
            raw=(": comment\r\n\r\ndata: "+json.dumps(note)+"\r\n\r\ndata: "+json.dumps(body)+"\r\n\r\n").encode()
            self.reply(body=raw,media="text/event-stream")
        else:
            self.reply(body=body,sid=sid if method=="initialize" else None)

server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
print(server.server_port,flush=True)
server.serve_forever()
