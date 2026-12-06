import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from jsonschema import Draft202012Validator
import intercaller as ic
from mcp_http import credential, validate_http
from mcp_stdio import lock, Client, Stdio
from session_runtime import Session

ROOT=Path(__file__).resolve().parents[1]
class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name)
        self.token=self.base/"token"
        self.token.write_text("fixture-token\n")
        self.token.chmod(0o600)
        self.server=subprocess.Popen(["/usr/bin/python3",str(ROOT/"tests/fixtures/mcp_http_server.py"),str(self.base)],stdout=subprocess.PIPE,text=True)
        self.addCleanup(self.stop)
        port=int(self.server.stdout.readline())
        self.endpoint={"url":f"http://127.0.0.1:{port}/mcp","timeout_ms":3000,
                       "protocol":"2025-11-25","credential_file":str(self.token)}
        self.selection={"alpha":{"permission":"read","presets":{"1":{"value":41}}}}

    def stop(self):
        self.server.terminate()
        self.server.wait(timeout=5)
        self.server.stdout.close()

    def mode(self,v):
        (self.base/"mode").write_text(v)

    def calls(self,method):
        p=self.base/"http-calls.jsonl"
        rows=[json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []
        return [x for x in rows if x["method"]==method or (x["rpc"] or {}).get("method")==method]

    def session(self):
        m=lock(self.endpoint,self.selection)
        base={"argument":{"register":":1","min":1,"max":4294967295},"result":":8","permission":"read"}
        for i,(op,pointer) in enumerate([("uint32","/value"),("type","/structuredContent"),("length","/structuredContent/items"),("subtree","/structuredContent")]):
            m["functions"].append(dict(base,name=op,label=16080+i,transport={"type":"mcp-resource","operation":op,
                "endpoint_sha256":ic.fingerprint(self.endpoint),"pointer":pointer}))
        p=self.base/"lock.json";p.write_text(ic.canonical(m))
        schema=json.loads((ROOT/"schemas/provider.schema.json").read_text())
        Draft202012Validator(schema).validate(m)
        fs=ic.registry([p])
        policy=self.base/"policy.json";policy.write_text(ic.canonical({"version":1,"grants":{str(f["label"]):ic.grant_for(f) for f in fs}}))
        s=Session(fs,policy)
        self.addCleanup(s.close)
        return s,fs

    def test_legacy_session_reuse_and_resources(self):
        s,fs=self.session()
        self.mode("sse")
        st,h,d=s.call(fs[0],1)
        self.assertEqual((st,d),(0,0))
        self.assertEqual(s.call(fs[2],h),(0,6,0))
        self.assertEqual(s.call(fs[3],h),(0,2,0))
        st,sub,d=s.call(fs[4],h)
        self.assertEqual((st,d),(0,0))
        self.assertEqual(s.call(fs[1],sub),(0,42,0))
        self.assertEqual(s.call(fs[0],1)[0],0)
        self.assertEqual(len(self.calls("initialize")),2) # discovery then runtime
        self.assertEqual(len(self.calls("tools/call")),2)
        self.assertEqual(self.calls("tools/call")[0]["sid"],self.calls("tools/call")[1]["sid"])
        self.assertTrue(all(x["auth"] for x in self.calls("POST")))
        s.close()
        self.assertEqual(len(self.calls("DELETE")),2)

    def test_modern_stateless_headers_no_session_or_replay(self):
        self.endpoint["protocol"]="2026-07-28"
        s,fs=self.session()
        self.assertEqual(s.call(fs[0],1)[0],0)
        self.mode("mrtr")
        self.assertEqual(s.call(fs[0],1),(ic.FAILED,0,3))
        self.assertEqual(len(self.calls("tools/call")),2)
        self.assertEqual(self.calls("initialize"),[])
        self.assertEqual(self.calls("DELETE"),[])
        for row in self.calls("POST"):
            self.assertIsNone(row["sid"])
            self.assertEqual(row["version"],"2026-07-28")
            self.assertEqual(row["route"],row["rpc"]["method"])
        self.assertEqual(self.calls("tools/call")[0]["name"],"alpha")

    def test_drift_redirect_and_credential_safety(self):
        s,fs=self.session()
        self.mode("drift")
        self.assertEqual(s.call(fs[0],1),(ic.FAILED,0,3))
        self.mode("redirect")
        self.assertEqual(s.call(fs[0],1),(ic.FAILED,0,3))
        self.assertEqual(self.calls("tools/call"),[])
        self.token.chmod(0o644)
        with self.assertRaises(ValueError):
            credential(str(self.token))
        self.token.chmod(0o600)
        link=self.base/"link";link.symlink_to(self.token)
        with self.assertRaises(OSError):
            credential(str(link))
        with self.assertRaises(ValueError):
            validate_http(dict(self.endpoint,url="http://example.org/mcp"))
        with self.assertRaises(ValueError):
            validate_http(dict(self.endpoint,url="https://a:b@example.org/mcp"))

    def test_timeout_no_retry(self):
        s,fs=self.session()
        self.mode("timeout")
        self.assertEqual(s.call(fs[0],1),(ic.TIMEOUT,0,0))
        self.assertEqual(len(self.calls("tools/call")),1)

if __name__=="__main__":
    unittest.main()
