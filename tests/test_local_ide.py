import http.client
from pathlib import Path
import tempfile
import json
import re
import sys
import threading
import unittest
from unittest.mock import Mock, patch

import local_ide as ide


def payload(**changes):
    return dict({"id": "a"*32, "mode": "run", "source": ide.STARTER, "stdin": ""}, **changes)


class InputTests(unittest.TestCase):
    def test_validated(self):
        self.assertEqual(ide.validated(payload()), payload())
        for p in (payload(mode="shell"), payload(id="wrong"), payload(source=""),
                  payload(source="x"*(ide.MAX_SOURCE+1)), payload(stdin="x"*(ide.MAX_INPUT+1)),
                  payload(source="\x00"), payload(compiler="/bin/sh"),
                  payload(profile="live"), payload(profile="synthetic",manifest="/tmp/other.json")):
            with self.subTest(keys=list(p)), self.assertRaises(ValueError):
                ide.validated(p)

    def test_bounded_streams_timeout_and_cancel(self):
        def execute(code, seconds=2, cancel=None):
            return ide.bounded([sys.executable, "-c", code], cancel or threading.Event(), seconds)
        r = execute("import sys; print(42); print('diag', file=sys.stderr)")
        self.assertEqual((r["status"], r["exit_code"], r["stdout"], r["stderr"]),
                         ("finished", 0, "42\n", "diag\n"))
        self.assertIsNotNone(r["first_output_ms"])
        r = execute("print('x'*100000)")
        self.assertEqual(r["status"], "output_limit")
        self.assertEqual(len(r["stdout"]), ide.MAX_OUTPUT)
        self.assertEqual(execute("import time; time.sleep(10)", .1)["status"], "timeout")
        cancelled = threading.Event()
        cancelled.set()
        self.assertEqual(execute("raise Exception()", cancel=cancelled)["status"], "stopped")

    def test_fixed_synthetic_grant(self):
        import intercaller as ic
        selection=[ide.autoload.IDENTITY]
        grants={"4800":ic.grant_for(selection[0])}
        cache=ide.SyntheticCache("/toolchain/include")
        with tempfile.TemporaryDirectory() as tmp:
            work=Path(tmp)
            def preprocess(*args):
                (work/"bindings.cio").write_bytes(b"raw immutable preprocessor output")
                return {"status":"finished","exit_code":0}
            with patch.object(ide,"bounded",side_effect=preprocess) as invoke:
                self.assertEqual(cache.prepare(work,threading.Event(),["sandbox"],selection,grants),
                                 (None,"bindings.cio",False))
                (work/"bindings.cio").write_bytes(b"mutated by linker")
                self.assertEqual(cache.prepare(work,threading.Event(),["sandbox"],selection,grants),
                                 (None,"bindings.cio",True))
                self.assertEqual((work/"bindings.cio").read_bytes(),b"raw immutable preprocessor output")
                self.assertEqual(invoke.call_count,1)
                with self.assertRaises(ValueError):
                    cache.prepare(work,threading.Event(),["sandbox"],selection,{})
    def test_artifact_cache(self):
        from ide_artifacts import ArtifactCache, MAX_ARTIFACT
        cache=ArtifactCache()
        with tempfile.TemporaryDirectory() as tmp:
            target=Path(tmp)/"program"
            target.write_bytes(b"\x7fELFfixture")
            diag={"status":"finished","exit_code":0,"elapsed_ms":123,"first_output_ms":None}
            cache.remember(("toolchain","source","grant"),target,diag)
            target.unlink()
            self.assertIsNone(cache.restore(("toolchain","changed","grant"),target))
            self.assertIsNone(cache.restore(("changed","source","grant"),target))
            self.assertIsNone(cache.restore(("toolchain","source","denied"),target))
            result=cache.restore(("toolchain","source","grant"),target)
            self.assertEqual(result["elapsed_ms"],0)
            self.assertEqual(target.read_bytes(),b"\x7fELFfixture")
            target.write_bytes(b"\x7fELF"+b"x"*MAX_ARTIFACT)
            cache.clear()
            cache.remember("large",target,diag)
            self.assertIsNone(cache.restore("large",target))
            target.unlink()
            target.symlink_to(Path(tmp)/"missing")
            cache.remember("symlink",target,diag)
            self.assertIsNone(cache.restore("symlink",target))

    def test_invalid_compiler(self):
        with self.assertRaises((ValueError, OSError)):
            ide.Runner("/bin/sh")


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.runner = Mock()
        self.runner.job.return_value = {"status": "completed"}
        self.runner.stop.return_value = True
        self.server = ide.server(self.runner)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.thread.join, 3)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.origin = "http://"+self.server.host
        status, page = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.token = re.search(r'const token="([0-9a-f]{64})"', page)[1]

    def request(self, method, path, data=None, headers=None):
        conn = http.client.HTTPConnection(self.server.host, timeout=3)
        try:
            conn.request(method, path, body=None if data is None else json.dumps(data), headers=headers or {})
            res = conn.getresponse()
            return res.status, res.read().decode()
        finally:
            conn.close()

    def headers(self, **changes):
        return dict({"Origin": self.origin, "X-Intercaller-Session": self.token,
                     "Content-Type": "application/json"}, **changes)

    def test_exact_origin_host_and_token(self):
        for h in (self.headers(Origin="http://evil.invalid"),
                  self.headers(Host="evil.invalid"),
                  self.headers(**{"X-Intercaller-Session": "bad"}),
                  {"Content-Type": "application/json"}):
            with self.subTest(headers=list(h)):
                self.assertEqual(self.request("POST", "/job", payload(), h)[0], 403)
        self.runner.job.assert_not_called()
        self.assertEqual(self.request("GET", "/", headers={"Host":"evil.invalid"})[0], 403)
        self.assertEqual(self.request("GET", "/../../etc/passwd")[0], 404)

    def test_job_and_stop(self):
        self.assertEqual(self.request("POST", "/job", payload(mode="shell"), self.headers())[0], 400)
        self.runner.job.assert_not_called()
        status, body = self.request("POST", "/job", payload(), self.headers())
        self.assertEqual((status, json.loads(body)), (200, {"status": "completed"}))
        self.runner.job.assert_called_once_with(payload())
        status, body = self.request("POST", "/stop", {"id": "a"*32}, self.headers())
        self.assertEqual((status, json.loads(body)), (200, {"stopped": True}))
        self.runner.stop.assert_called_once_with("a"*32)

    def test_oversized_and_nonjson(self):
        self.assertEqual(self.request("POST", "/job", payload(source="x"*(ide.MAX_SOURCE+1)), self.headers())[0], 400)
        self.assertEqual(self.request("POST", "/job", payload(), self.headers(**{"Content-Type":"text/plain"}))[0], 400)
        self.runner.job.assert_not_called()


if __name__ == "__main__":
    unittest.main()
