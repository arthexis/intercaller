"""Local plain INTERCAL IDE. Linux Bubblewrap required; no unsandboxed fallback."""
import argparse
import contextlib
import hmac
import http.server
import json
import os
from pathlib import Path
import re
import secrets
import selectors
import shutil
import signal
import subprocess
import tempfile
import threading
import time

MAX_SOURCE = 65536
MAX_INPUT = 16384
MAX_REQUEST = 500000
MAX_OUTPUT = 65536
COMPILE_SECONDS = 12
RUN_SECONDS = 3
STARTER = "DO .1 <- #42\nPLEASE READ OUT .1\nDO GIVE UP\nDO GIVE UP\n"


def compiler_mount(path):
    """Only distro ick or the documented immutable rootless toolchain layout."""
    p = Path(path).resolve(strict=True)
    if not p.is_file() or not os.access(p, os.X_OK):
        raise ValueError("Compiler is not executable")
    if p == Path("/usr/bin/ick"):
        return [], "/usr/bin/ick"
    root = p.parent.parent
    if (p.name != "ick" or p.parent.name != "bin" or
            root.parent.name != "releases" or
            not re.fullmatch(r"[0-9a-f]{64}", root.name) or
            not (root / "usr/bin/ick").is_file()):
        raise ValueError("Use /usr/bin/ick or an installed pinned Intercaller toolchain")
    return ["--ro-bind", str(root), "/toolchain"], "/toolchain/bin/ick"


def sandbox_prefix(work, mounts):
    # The only writable host mount is the private job directory. No home,
    # /run, host /proc, credentials, project files or host networking.
    args = ["/usr/bin/prlimit", "--core=0", "--cpu=12", "--as=1073741824",
            "--fsize=4194304", "--nofile=128", "--nproc=512", "--",
            "/usr/bin/bwrap", "--unshare-all", "--die-with-parent",
            "--new-session", "--cap-drop", "ALL", "--clearenv",
            "--ro-bind", "/usr", "/usr"]
    for name in ("/bin", "/lib", "/lib64", "/sbin"):
        if os.path.exists(name):
            args += ["--ro-bind", name, name]
    if os.path.isdir("/usr/local"):
        args += ["--tmpfs", "/usr/local"]
    args += ["--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
             "--dir", "/etc", "--bind", str(work), "/work", "--chdir", "/work",
             "--setenv", "HOME", "/tmp", "--setenv", "PATH", "/usr/bin:/bin",
             "--setenv", "LANG", "C", "--setenv", "LC_ALL", "C"]
    return args + mounts + ["--"]


def kill_group(p):
    with contextlib.suppress(ProcessLookupError):
        os.killpg(p.pid, signal.SIGKILL)


def bounded(argv, cancel, seconds, stdin=None):
    """Separate bounded streams, monotonic deadlines, cancel process group."""
    started = time.monotonic()
    first = None
    buffers = [bytearray(), bytearray()]
    status = "finished"
    if cancel.is_set():
        return {"status": "stopped", "exit_code": None, "stdout": "", "stderr": "",
                "elapsed_ms": 0, "first_output_ms": None}
    try:
        p = subprocess.Popen(argv, stdin=stdin if stdin is not None else subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             start_new_session=True, env={"PATH": "/usr/bin:/bin", "LANG": "C"})
    except OSError:
        return {"status": "unavailable", "exit_code": None, "stdout": "",
                "stderr": "Required isolated execution tool unavailable.",
                "elapsed_ms": 0, "first_output_ms": None}
    try:
        with selectors.DefaultSelector() as sel:
            for i, f in enumerate((p.stdout, p.stderr)):
                os.set_blocking(f.fileno(), False)
                sel.register(f, selectors.EVENT_READ, i)
            deadline = started + seconds
            while sel.get_map() or p.poll() is None:
                if cancel.is_set():
                    status = "stopped"
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    status = "timeout"
                    break
                for key, _ in sel.select(min(remaining, .05)):
                    try:
                        data = os.read(key.fd, 4096)
                    except BlockingIOError:
                        continue
                    if not data:
                        sel.unregister(key.fileobj)
                        continue
                    if first is None and key.data == 0:
                        first = time.monotonic()
                    free = MAX_OUTPUT - sum(map(len, buffers))
                    buffers[key.data].extend(data[:free])
                    if len(data) > free:
                        status = "output_limit"
                        break
                if status != "finished":
                    break
    finally:
        kill_group(p)
        p.wait(timeout=2)
        p.stdout.close()
        p.stderr.close()
    return {"status": status, "exit_code": p.returncode if status == "finished" else None,
            "stdout": buffers[0].decode("utf-8", errors="replace"),
            "stderr": buffers[1].decode("utf-8", errors="replace"),
            "elapsed_ms": round((time.monotonic()-started)*1000, 2),
            "first_output_ms": None if first is None else round((first-started)*1000, 2)}


def validated(payload):
    if (type(payload) is not dict or set(payload) != {"id", "mode", "source", "stdin"} or
            not all(type(v) is str for v in payload.values()) or
            not re.fullmatch(r"[0-9a-f]{32}", payload["id"]) or
            payload["mode"] not in ("compile", "run") or
            not 0 < len(payload["source"].encode("utf-8")) <= MAX_SOURCE or
            len(payload["stdin"].encode("utf-8")) > MAX_INPUT or
            "\x00" in payload["source"] or "\x00" in payload["stdin"]):
        raise ValueError("Invalid job")
    return payload


class Runner:
    def __init__(self, compiler):
        self.mounts, self.ick = compiler_mount(compiler)
        self.lock = threading.Condition()
        self.active = None
        self.closed = False

    def preflight(self):
        with tempfile.TemporaryDirectory(prefix="intercaller-ide-") as tmp:
            result = bounded(sandbox_prefix(tmp, self.mounts) +
                             ["/usr/bin/test", "-x", self.ick], threading.Event(), 3)
            if result["status"] != "finished" or result["exit_code"] != 0:
                raise RuntimeError("Required Bubblewrap isolation or compiler unavailable")

    def stop(self, job_id):
        with self.lock:
            if self.active is None or self.active[0] != job_id:
                return False
            self.active[1].set()
            return True

    def close(self):
        with self.lock:
            self.closed = True
            if self.active is not None:
                self.active[1].set()
            self.lock.wait_for(lambda: self.active is None, timeout=3)

    def job(self, payload):
        p = validated(payload)
        cancel = threading.Event()
        with self.lock:
            if self.closed:
                return {"status": "unavailable"}
            if self.active is not None:
                return {"status": "busy"}
            self.active = (p["id"], cancel)
        try:
            with tempfile.TemporaryDirectory(prefix="intercaller-ide-") as tmp:
                path = Path(tmp)
                (path / "program.i").write_text(p["source"], encoding="utf-8")
                (path / "stdin").write_text(p["stdin"], encoding="utf-8")
                prefix = sandbox_prefix(tmp, self.mounts)
                compile_result = bounded(prefix + [self.ick, "-b", "program.i"],
                                         cancel, COMPILE_SECONDS)
                result = {"status": "compile_failed", "compile": compile_result, "run": None}
                if compile_result["status"] != "finished" or compile_result["exit_code"] != 0:
                    if compile_result["status"] != "finished":
                        result["status"] = compile_result["status"]
                    return result
                if p["mode"] == "compile":
                    result["status"] = "compiled"
                    return result
                with (path / "stdin").open("rb") as inp:
                    run_result = bounded(prefix + ["/work/program", "+wimpmode"], cancel,
                                         RUN_SECONDS, stdin=inp)
                result["run"] = run_result
                result["status"] = (("completed" if run_result["exit_code"] == 0 else "run_failed")
                                    if run_result["status"] == "finished" else run_result["status"])
                return result
        finally:
            with self.lock:
                self.active = None
                self.lock.notify_all()


PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Intercaller IDE</title>
<style nonce="NONCE">
body{font:16px system-ui;margin:24px;max-width:1100px;background:#172029;color:#edf2f7}
h1{font-size:22px}label{display:block;margin:12px 0 6px}textarea,pre{box-sizing:border-box;width:100%;padding:12px;background:#0c131a;color:#edf2f7;border:1px solid #506070;border-radius:6px;font:14px monospace}
textarea{min-height:80px}#source{min-height:220px}pre{min-height:44px;white-space:pre-wrap;overflow-wrap:anywhere}button{padding:9px 16px;margin:12px 8px 0 0}#status{font-weight:600}
</style><h1>Intercaller · local IDE</h1>
<p>Plain INTERCAL · isolated execution · no live extensions</p>
<label for="source">Source</label><textarea id="source" spellcheck="false">STARTER</textarea>
<label for="stdin">Standard input</label><textarea id="stdin" spellcheck="false"></textarea>
<button id="run">Run (Ctrl+Enter)</button><button id="compile">Compile</button><button id="stop" disabled>Stop</button>
<p id="status" role="status">Ready</p>
<label>Compiler diagnostics</label><pre id="diagnostics"></pre>
<label>Standard output</label><pre id="stdout"></pre>
<label>Standard error</label><pre id="stderr"></pre>
<script nonce="NONCE">
const token="TOKEN", el=id=>document.getElementById(id);
let active=null, revision=0;
for(const field of ["source","stdin"])el(field).addEventListener("input",()=>revision++);
async function post(path, data){
 const r=await fetch(path,{method:"POST",headers:{"Content-Type":"application/json","X-Intercaller-Session":token},body:JSON.stringify(data)});
 if(!r.ok)throw Error("Request rejected: "+r.status);
 return r.json();
}
async function start(mode){
 if(active)return;
 const id=Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,"0")).join("");
 const rev=revision;active=id;el("run").disabled=true;el("compile").disabled=true;el("stop").disabled=false;
 el("status").textContent="Compiling…";
 for(const field of ["diagnostics","stdout","stderr"])el(field).textContent="";
 try {
   const r=await post("/job",{id,mode,source:el("source").value,stdin:el("stdin").value});
   if(rev!==revision){el("status").textContent="Source changed; previous result discarded";return;}
   el("status").textContent=r.status+(r.compile?" · compile "+r.compile.elapsed_ms+" ms":"")+(r.run?" · run "+r.run.elapsed_ms+" ms":"");
   if(r.compile)el("diagnostics").textContent=r.compile.stdout+r.compile.stderr;
   if(r.run){el("stdout").textContent=r.run.stdout;el("stderr").textContent=r.run.stderr;}
 }catch(e){el("status").textContent="Job unavailable";}
 finally{active=null;el("run").disabled=false;el("compile").disabled=false;el("stop").disabled=true;}
}
el("run").onclick=()=>start("run");el("compile").onclick=()=>start("compile");
el("stop").onclick=()=>{if(active)post("/stop",{id:active}).catch(()=>{});};
document.addEventListener("keydown",e=>{if((e.ctrlKey||e.metaKey)&&e.key==="Enter"){e.preventDefault();start("run");}});
</script></html>"""


def server(runner, port=0):
    token = secrets.token_hex(32)
    nonce = secrets.token_hex(16)

    class Handler(http.server.BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(5)

        def log_message(self, *_):
            pass

        def reply(self, code, data, kind="application/json"):
            body = data.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; script-src 'nonce-"+nonce+"'; style-src 'nonce-"+nonce+
                             "'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(body)

        def valid_host(self):
            return self.headers.get_all("Host") == [self.server.host]

        def do_GET(self):
            if not self.valid_host() or self.headers.get("Sec-Fetch-Site") == "cross-site":
                self.reply(403, "{}")
            elif self.path != "/":
                self.reply(404, "{}")
            else:
                self.reply(200, PAGE.replace("NONCE", nonce).replace("TOKEN", token)
                           .replace("STARTER", STARTER), "text/html; charset=utf-8")

        def do_POST(self):
            supplied = self.headers.get_all("X-Intercaller-Session")
            if (not self.valid_host() or self.headers.get_all("Origin") != ["http://"+self.server.host]
                    or not supplied or len(supplied) != 1 or
                    not hmac.compare_digest(supplied[0].encode(), token.encode())):
                self.reply(403, "{}")
                return
            try:
                length = self.headers.get_all("Content-Length")
                if (self.headers.get("Transfer-Encoding") or not length or len(length) != 1 or
                        not re.fullmatch(r"[0-9]{1,6}", length[0]) or
                        not 0 < int(length[0]) <= MAX_REQUEST or
                        self.headers.get_content_type() != "application/json"):
                    raise ValueError()
                data = json.loads(self.rfile.read(int(length[0])))
                if self.path == "/job":
                    result = runner.job(validated(data))
                elif (self.path == "/stop" and type(data) is dict and set(data) == {"id"} and
                      type(data["id"]) is str and re.fullmatch(r"[0-9a-f]{32}", data["id"])):
                    result = {"stopped": runner.stop(data["id"])}
                else:
                    raise ValueError()
            except (ValueError, UnicodeError, OSError, RecursionError):
                self.reply(400, "{}")
                return
            self.reply(200, json.dumps(result))

    class LocalServer(http.server.ThreadingHTTPServer):
        # Bound HTTP workers independently of the one active compiler job.
        slots = threading.BoundedSemaphore(8)

        def process_request(self, request, client_address):
            if not self.slots.acquire(blocking=False):
                self.shutdown_request(request)
                return
            try:
                super().process_request(request, client_address)
            except BaseException:
                self.slots.release()
                raise

        def process_request_thread(self, request, client_address):
            try:
                super().process_request_thread(request, client_address)
            finally:
                self.slots.release()

    httpd = LocalServer(("127.0.0.1", port), Handler)
    httpd.host = "127.0.0.1:"+str(httpd.server_address[1])
    return httpd


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", default=shutil.which("ick"))
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    if os.getuid() == 0:
        parser.exit(1, "Run as a regular local user.\n")
    if not args.compiler:
        parser.exit(1, "C-INTERCAL compiler (ick) missing; use --compiler.\n")
    try:
        runner = Runner(args.compiler)
        runner.preflight()
        with server(runner, args.port) as httpd:
            print("http://"+httpd.host, flush=True)
            try:
                httpd.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                runner.close()
    except (ValueError, RuntimeError, OSError):
        parser.exit(1, "Compiler or required Linux isolation unavailable. No unsandboxed execution.\n")


if __name__ == "__main__":
    main()
