"""Local INTERCAL IDE with a fixed synthetic demo. Bubblewrap required."""
import argparse
import contextlib
import hmac
import html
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
import compiler_autoload as autoload

MAX_SOURCE = 65536
MAX_INPUT = 16384
MAX_REQUEST = 500000
MAX_OUTPUT = 65536
COMPILE_SECONDS = 12
RUN_SECONDS = 3
STARTER = "DO .1 <- #42\nPLEASE READ OUT .1\nDO GIVE UP\nDO GIVE UP\n"
ROOT = Path(__file__).resolve().parent
DEMO_DIR = ROOT / "examples/ide"
DEMO_SOURCE = (DEMO_DIR / "identity.i").read_text(encoding="utf-8")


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
    if (type(payload) is not dict or set(payload) not in ({"id", "mode", "source", "stdin"}, {"id", "mode", "source", "stdin", "profile"}) or
            not all(type(v) is str for v in payload.values()) or
            not re.fullmatch(r"[0-9a-f]{32}", payload["id"]) or
            payload["mode"] not in ("compile", "run") or
            payload.get("profile", "plain") not in ("plain", "synthetic") or
            not 0 < len(payload["source"].encode("utf-8")) <= MAX_SOURCE or
            len(payload["stdin"].encode("utf-8")) > MAX_INPUT or
            "\x00" in payload["source"] or "\x00" in payload["stdin"]):
        raise ValueError("Invalid job")
    return payload

def prepare_synthetic(path, cancel, prefix, selected, grants):
    """Copy only selected reviewed bindings and existing grant authority."""
    import intercaller as ic
    if selected != [autoload.IDENTITY] or grants.get("4800") != ic.grant_for(autoload.IDENTITY):
        raise ValueError("Unexpected synthetic selection or grant")
    for name in ("intercaller.py", "native_bridge.h"):
        shutil.copyfile(ROOT / name, path / name)
    (path / "identity.json").write_text(ic.canonical({"version": 1, "provider": "demo",
        "functions": [{k: v for k, v in f.items() if k != "provider"} for f in selected]}), encoding="utf-8")
    (path / "policy.json").write_text(ic.canonical({"version": 1, "grants": {"4800": grants["4800"]}}), encoding="utf-8")
    return bounded(prefix + ["/usr/bin/python3", "-I", "-B", "/work/intercaller.py",
                             "generate", "/work/identity.json", "--policy", "/work/policy.json",
                             "-o", "/work/bindings.c"], cancel, 3)


def resolution_failure(message, elapsed):
    return {"status": "binding_failed", "compile": {"status": "finished", "exit_code": 2,
            "stdout": "", "stderr": str(message)+"\n", "elapsed_ms": elapsed,
            "first_output_ms": None}, "run": None, "bindings": []}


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
                command = [self.ick, "-b", "program.i"]
                selected = []
                resolution_started = time.monotonic()
                if p.get("profile", "plain") == "synthetic" and autoload.needs_probe(p["source"]):
                    try:
                        autoload.validate_probe_source(p["source"])
                        probe = bounded(prefix + [self.ick, "-b", "-e", "-c", "program.i"], cancel, COMPILE_SECONDS)
                        if probe["status"] != "finished" or probe["exit_code"] != 0:
                            return {"status": "compile_failed" if probe["status"] == "finished" else probe["status"],
                                    "compile": probe, "run": None, "bindings": []}
                        definitions, calls, reverse, registers = autoload.inspect_probe(path / "program.c")
                        (path / "program.c").unlink()
                        functions, grants = autoload.synthetic_registry(DEMO_DIR / "identity.json",
                            DEMO_DIR / "identity-lock.json", DEMO_DIR / "identity-policy.json")
                        selected = autoload.resolve(definitions, calls, reverse, registers, functions, grants)
                        if selected:
                            generated = prepare_synthetic(path, cancel, prefix, selected, grants)
                            if generated["status"] != "finished" or generated["exit_code"] != 0:
                                return {"status": "binding_failed" if generated["status"] == "finished" else generated["status"],
                                        "compile": generated, "run": None, "bindings": []}
                            command = [self.ick, "-b", "-e", "program.i", "bindings.c"]
                    except (OSError, ValueError) as error:
                        return resolution_failure(error, round((time.monotonic()-resolution_started)*1000, 2))
                resolution_ms = round((time.monotonic()-resolution_started)*1000, 2)
                compile_result = bounded(prefix + command, cancel, COMPILE_SECONDS)
                result = {"status": "compile_failed", "compile": compile_result, "run": None,
                          "bindings": [f["label"] for f in selected], "resolution_ms": resolution_ms}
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
<p>Isolated INTERCAL · optional synthetic identity · no live providers</p>
<label><input type="checkbox" id="auto"> Compile on edit (250 ms debounce)</label>
<label for="profile">Bindings</label><select id="profile"><option value="plain">Plain INTERCAL</option><option value="synthetic">Autoload synthetic extensions</option></select>
<button id="demo">Load identity example</button>
<label for="source">Source</label><textarea id="source" spellcheck="false">STARTER</textarea>
<label for="stdin">Standard input</label><textarea id="stdin" spellcheck="false"></textarea>
<button id="run">Run (Ctrl+Enter)</button><button id="compile">Compile</button><button id="stop" disabled>Stop</button>
<p id="status" role="status">Ready</p>
<label>Compiler diagnostics</label><pre id="diagnostics"></pre>
<label>Standard output</label><pre id="stdout"></pre>
<label>Standard error</label><pre id="stderr"></pre>
<script nonce="NONCE">
const token="TOKEN", el=id=>document.getElementById(id);
const demoSource=DEMO_JSON;
let active=null, revision=0, timer=null, pending=false, editAt=0;
function clearPending(){
 clearTimeout(timer);timer=null;pending=false;
}
function edited(){
 revision++;editAt=performance.now();
 el("status").textContent="Edited";delete el("status").dataset.feedbackMs;delete el("status").dataset.firstOutputMs;
 for(const field of ["diagnostics","stdout","stderr"])el(field).textContent="";
 clearPending();
 if(active && active.mode==="compile")post("/stop",{id:active.id}).catch(()=>{});
 if(el("auto").checked && el("source").value.trim()){
   timer=setTimeout(()=>{timer=null;pending=true;drain();},250);
 }
}
function drain(){
 if(pending && !active && el("auto").checked){pending=false;start("compile",true);}
}
for(const field of ["source","stdin"])el(field).addEventListener("input",edited);
el("profile").addEventListener("change",edited);
el("auto").addEventListener("change",()=>{if(el("auto").checked)edited();else clearPending();});
el("demo").onclick=()=>{el("profile").value="synthetic";el("source").value=demoSource;edited();};
async function post(path, data){
 const r=await fetch(path,{method:"POST",headers:{"Content-Type":"application/json","X-Intercaller-Session":token},body:JSON.stringify(data)});
 if(!r.ok)throw Error("Request rejected: "+r.status);
 return r.json();
}
async function start(mode, automatic=false){
 if(active)return;
 if(!automatic)clearPending();
 const id=Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,"0")).join("");
 const rev=revision, started=performance.now();active={id,mode};el("run").disabled=true;el("compile").disabled=true;el("stop").disabled=false;
 el("status").textContent="Compiling…";delete el("status").dataset.feedbackMs;delete el("status").dataset.firstOutputMs;
 for(const field of ["diagnostics","stdout","stderr"])el(field).textContent="";
 try {
   const r=await post("/job",{id,mode,source:el("source").value,stdin:el("stdin").value,profile:el("profile").value});
   if(rev!==revision)return;
   el("status").textContent=r.status+(r.compile?" · compile "+r.compile.elapsed_ms+" ms":"")+(r.run?" · run "+r.run.elapsed_ms+" ms":"")+(r.bindings?.length?" · bindings "+r.bindings.join(", "):"");
   if(r.compile)el("diagnostics").textContent=r.compile.stdout+r.compile.stderr;
   if(r.run){el("stdout").textContent=r.run.stdout;el("stderr").textContent=r.run.stderr;}
   el("status").dataset.feedbackMs=(performance.now()-(automatic?editAt:started)).toFixed(2);
   el("status").dataset.firstOutputMs=r.run?.first_output_ms??"";
 }catch(e){if(rev===revision)el("status").textContent="Job unavailable";}
 finally{active=null;el("run").disabled=false;el("compile").disabled=false;el("stop").disabled=true;drain();}
}
el("run").onclick=()=>start("run");el("compile").onclick=()=>start("compile");
el("stop").onclick=()=>{clearPending();if(active)post("/stop",{id:active.id}).catch(()=>{});};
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
                           .replace("STARTER", html.escape(STARTER)).replace("DEMO_JSON", json.dumps(DEMO_SOURCE).replace("<", "\\u003c")), "text/html; charset=utf-8")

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
