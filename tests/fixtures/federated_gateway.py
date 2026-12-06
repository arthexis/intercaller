#!/usr/bin/python3
"""Synthetic federated gateway, based on public GWay contracts, not live infrastructure."""
import json
from pathlib import Path
import sys
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
base=Path(sys.argv[1])
node={"type":"string","pattern":"^[a-z][a-z0-9-]{1,63}$"}
integer=lambda lo,hi:{"type":"integer","minimum":lo,"maximum":hi}
def tool(name,props,required=(),scope="read"):
    security=[{"type":"oauth2","scopes":["gway:"+scope]}]
    return {"name":name,"description":"Synthetic declaration only",
            "inputSchema":{"type":"object","properties":props,"required":list(required),"additionalProperties":False},
            "annotations":{"readOnlyHint":scope=="read"},
            "securitySchemes":security,"_meta":{"securitySchemes":security}}
tools=[
    tool("agentops__status",{"node":node}),
    tool("odoo__crm_stage_list",{"limit":integer(1,100),"offset":integer(0,10000),"node":node}),
    tool("odoo__crm_opportunity_search",{"limit":integer(1,100),"offset":integer(0,10000),
          "porsche_ticket":{"type":"string","pattern":"^[0-9]{1,12}$"},"node":node}),
    tool("lcd_sound__lcd",{"action":{"enum":["clear","show","status"]},"line1":{"type":"string","maxLength":160},
          "line2":{"type":"string","maxLength":160},"seconds":integer(1,300),"node":node},("action","node"),"execute"),
    tool("lcd_sound__sound",{"action":{"enum":["mute","play","status","toggle","unmute"]},
          "name":{"enum":["ok","notice","warning","error","critical","attention","busy","email","noise","undervoltage"]},
          "sequence":{"type":"string","maxLength":4096},"node":node},("action","node"),"execute")]
# Deliberately exceed old 128-tool and 64 KiB JSON-frame limits.
for i in range(150):
    extra=tool("synthetic__extra_"+str(i),{})
    extra["description"]="x"*360
    tools.append(extra)
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def reply(self,status,msg=None,version=None):
        raw=json.dumps(msg,separators=(",",":")).encode() if msg is not None else b""
        self.send_response(status);self.send_header("Content-Length",str(len(raw)))
        self.send_header("Content-Type","application/json")
        if version:self.send_header("MCP-Protocol-Version",version)
        self.end_headers();self.wfile.write(raw)
    def do_POST(self):
        req=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        method=req["method"];params=req.get("params",{})
        token=self.headers.get("Authorization")
        mode=(base/"mode").read_text().strip() if (base/"mode").exists() else ""
        with (base/"calls.jsonl").open("a") as f:
            f.write(json.dumps({"method":method,"params":params,"authorized":token in ("Bearer fixture-read","Bearer fixture-execute")})+"\n")
        if token not in ("Bearer fixture-read","Bearer fixture-execute"):
            return self.reply(401)
        if self.headers.get("X-Gway-Caller-Scope") or self.headers.get("Origin"):
            return self.reply(403)
        version=self.headers.get("MCP-Protocol-Version","2025-03-26")
        if version not in ("2025-03-26","2026-07-28"):return self.reply(400)
        modern=version=="2026-07-28"
        if modern and params.get("_meta",{}).get("io.modelcontextprotocol/protocolVersion")!=version:
            return self.reply(400)
        if method=="server/discover" and modern:
            result={"supportedVersions":[version,"2025-03-26"],"capabilities":{"tools":{}}}
        elif method=="initialize" and not modern:
            result={"protocolVersion":version,"capabilities":{"tools":{}},"serverInfo":{"name":"synthetic","version":"1"}}
        elif method=="notifications/initialized" and not modern:
            return self.reply(202)
        elif method=="tools/list":
            catalog=json.loads(json.dumps(tools))
            if mode=="scope-drift":
                for t in catalog:
                    if t["name"]=="agentops__status":
                        t["securitySchemes"][0]["scopes"]=["gway:execute"]
                        t["_meta"]["securitySchemes"]=t["securitySchemes"]
            result={"tools":catalog}
        elif method=="tools/call":
            name=params["name"];args=params["arguments"]
            if name.startswith("lcd_sound__") and token!="Bearer fixture-execute":
                return self.reply(401)
            if name=="agentops__status":
                data={"admission":{"available":True,"active_count":0,"capacity":3}}
            elif name=="odoo__crm_stage_list":
                assert "node" not in args
                data={"records":[{"id":17}],"count":1}
            elif name=="odoo__crm_opportunity_search":
                data={"records":[],"count":0}
            elif name.startswith("lcd_sound__") and args["action"]=="status":
                data={"ok":True,"muted":True}
            else:
                return self.reply(403)
            result={"content":[{"type":"text","text":json.dumps(data)}]}
        else:return self.reply(400)
        if modern:result["resultType"]="complete"
        self.reply(200,{"jsonrpc":"2.0","id":req["id"],"result":result},version)
server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
print(server.server_port,flush=True)
server.serve_forever()
