"""Real headless Chromium acceptance and latency sampling. Requires websockets.
Only opens temporary loopback IDE instances and disposable browser profiles.
"""
import argparse
import asyncio
import contextlib
import json
import math
import os
from pathlib import Path
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import websockets

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import local_ide as ide


class ObservedRunner(ide.Runner):
    def __init__(self, compiler):
        super().__init__(compiler)
        self.calls = []
        self.stops = []
        self.hold_next = False
        self.held = threading.Event()
        self.release = threading.Event()

    def job(self, payload):
        self.calls.append((payload["mode"], payload.get("profile", "plain")))
        result = super().job(payload)
        if self.hold_next:
            self.hold_next = False
            self.held.set()
            self.release.wait(4)
        return result

    def stop(self, job_id):
        self.stops.append(job_id)
        return super().stop(job_id)


@contextlib.contextmanager
def session(compiler):
    runner = ObservedRunner(compiler)
    runner.preflight()
    with ide.server(runner) as httpd:
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            yield runner, "http://"+httpd.host+"/"
        finally:
            runner.release.set()
            runner.close()
            httpd.shutdown()
            thread.join(3)


@contextlib.contextmanager
def browser(executable):
    with tempfile.TemporaryDirectory(prefix="intercaller-chromium-") as tmp:
        proc = subprocess.Popen([executable, "--headless=new", "--disable-gpu",
            "--disable-background-networking", "--disable-component-update",
            "--disable-sync", "--disable-default-apps", "--disable-extensions",
            "--no-first-run", "--no-default-browser-check", "--no-proxy-server",
            "--remote-debugging-address=127.0.0.1", "--remote-debugging-port=0",
            "--user-data-dir="+tmp, "about:blank"], stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, start_new_session=True,
            env={"PATH":"/usr/bin:/bin","HOME":tmp,"LANG":"C","XDG_CONFIG_HOME":tmp})
        try:
            port_file = Path(tmp)/"DevToolsActivePort"
            deadline = time.monotonic()+30
            while not port_file.exists():
                if proc.poll() is not None or time.monotonic()>deadline:
                    raise RuntimeError("Chromium could not start with its normal sandbox")
                time.sleep(.05)
            port = int(port_file.read_text().splitlines()[0])
            with urllib.request.urlopen("http://127.0.0.1:"+str(port)+"/json/list",timeout=3) as response:
                pages = json.load(response)
            yield next(p["webSocketDebuggerUrl"] for p in pages if p["type"]=="page")
        finally:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid,signal.SIGTERM)
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(proc.pid,signal.SIGKILL)
                proc.wait(timeout=3)


class Page:
    def __init__(self, ws):
        self.ws = ws
        self.i = 0

    async def call(self, method, **params):
        self.i += 1
        await self.ws.send(json.dumps({"id":self.i,"method":method,"params":params}))
        while True:
            obj = json.loads(await asyncio.wait_for(self.ws.recv(),timeout=10))
            if obj.get("id") == self.i:
                if "error" in obj:
                    raise RuntimeError("DevTools command failed")
                return obj["result"]

    async def js(self, code):
        r = await self.call("Runtime.evaluate", expression=code, returnByValue=True, awaitPromise=True)
        if "exceptionDetails" in r:
            raise RuntimeError("Browser script failed")
        return r["result"].get("value")

    async def wait(self, expr, seconds=8):
        deadline = time.monotonic()+seconds
        while time.monotonic()<deadline:
            value = await self.js(expr)
            if value:
                return value
            await asyncio.sleep(.03)
        status = await self.js("document.querySelector('#status')?.textContent")
        raise AssertionError("Browser condition timed out: "+str(status))

    async def load(self, url):
        await self.call("Page.navigate", url=url)
        await self.wait("document.readyState==='complete' && location.href==="+json.dumps(url)+" && !!document.querySelector('#auto')")

    async def edit(self, source):
        await self.js("(()=>{const e=document.querySelector('#source');e.value="+json.dumps(source)+
                      ";e.dispatchEvent(new Event('input',{bubbles:true}));return true})()")

    async def click(self, name):
        await self.js("document.getElementById("+json.dumps(name)+").click()")

    async def status(self, state):
        return await self.wait("document.querySelector('#status').textContent.startsWith("+
                               json.dumps(state)+") && Number(document.querySelector('#status').dataset.feedbackMs)")

    async def output(self):
        return await self.js("document.querySelector('#stdout').textContent")


async def acceptance(page, compiler):
    with session(compiler) as (runner,url):
        await page.load(url)
        await page.click("run")
        await page.status("completed")
        assert await page.output()=="42\n"
        await page.click("demo")
        await page.click("run")
        await page.status("completed")
        assert await page.output()=="42\n0\n0\n"
        assert runner.calls[-1]==("run","synthetic")
        if runner.toolchain:
            await page.click("run")
            await page.status("completed")
            assert await page.output()=="42\n0\n0\n"
            assert await page.js("document.querySelector('#status').textContent.includes('reused executable')")

        assert await page.js("document.querySelector('#status').textContent.includes('bindings 4800')")
        await page.edit(ide.DEMO_SOURCE.replace("(4800)", "(4801)"))
        await page.click("compile")
        await page.status("binding_failed")
        assert await page.js("document.querySelector('#diagnostics').textContent.includes('(4801)')")
        await page.edit(ide.STARTER)
        await page.click("run")
        await page.status("completed")
        assert await page.output()=="42\n"
        assert not await page.js("document.querySelector('#status').textContent.includes('bindings')")

        await page.js("document.querySelector('#profile').value='plain';document.querySelector('#profile').dispatchEvent(new Event('change'))")
        await page.edit(ide.STARTER)
        await page.click("auto")
        await page.status("compiled")
        assert await page.output()==""
        before=len(runner.calls)
        await page.edit("DO (4999) NEXT\nPLEASE DO GIVE UP\nDO GIVE UP\nDO GIVE UP\n")
        await page.edit(ide.STARTER.replace("#42","#43"))
        await page.edit(ide.STARTER.replace("#42","#44"))
        await page.status("compiled")
        assert len(runner.calls)==before+1 and runner.calls[-1]==("compile","plain")
        # Deliberately hold a completed invalid-source response until newer
        # source exists. The actual browser must discard stale diagnostics.
        runner.hold_next=True
        runner.held.clear()
        runner.release.clear()
        await page.edit("DO (4999) NEXT\nPLEASE DO GIVE UP\nDO GIVE UP\nDO GIVE UP\n")
        deadline=time.monotonic()+6
        while not runner.held.is_set() and time.monotonic()<deadline:
            await asyncio.sleep(.02)
        assert runner.held.is_set()
        await page.edit(ide.STARTER.replace("#42","#45"))
        runner.release.set()
        await page.status("compiled")
        assert runner.stops and await page.output()==""
        assert not await page.js("document.querySelector('#diagnostics').textContent.includes('4999')")
        await page.click("auto")
        await page.click("run")
        await page.status("completed")
        assert await page.output()=="45\n"
        # Actual click/stop of looping native program, no auto execution.
        await page.edit("DO (1) NEXT\nPLEASE DO GIVE UP\n(1) DO FORGET #1\nDO (1) NEXT\n")
        await page.click("run")
        deadline=time.monotonic()+3
        while runner.active is None and time.monotonic()<deadline:
            await asyncio.sleep(.02)
        assert runner.active is not None
        await page.click("stop")
        await page.status("stopped")
        print(json.dumps({"browser":"passed","checks":["plain run","synthetic identity","unknown extension","no binding on plain source","debounce",
                "compile-only","stale response discard","supersession stop request","explicit Stop"]}),flush=True)


def stats(values):
    ordered=sorted(values)
    return {"n":len(values),"p50_ms":round(statistics.median(values),2),
            "p95_ms":round(ordered[math.ceil(.95*len(ordered))-1],2)}


async def benchmark(page, compiler, cold, warm, profile="plain"):
    # Cold = first action of a fresh IDE server/page session; OS/browser caches
    # not flushed. Warm = subsequent actions of one session. No wall-clock CI gate.
    result={}
    for mode in ("compile","run"):
        a=[];b=[]
        for i in range(cold):
            with session(compiler) as (_,url):
                await page.load(url)
                if profile=="synthetic": await page.click("demo")
                if mode=="compile":
                    await page.click("auto")
                    a.append(await page.status("compiled"))
                else:
                    await page.click("run")
                    a.append(await page.status("completed"))
        with session(compiler) as (_,url):
            await page.load(url)
            if profile=="synthetic": await page.click("demo")
            if mode=="compile":
                await page.click("auto")
                await page.status("compiled")
                for i in range(warm):
                    await page.edit((ide.DEMO_SOURCE if profile=="synthetic" else ide.STARTER).replace("#42","#"+str(43+i)))
                    b.append(await page.status("compiled"))
            else:
                await page.click("run")
                await page.status("completed")
                for i in range(warm):
                    await page.click("run")
                    b.append(await page.status("completed"))
        result[mode]={"cold":stats(a),"warm":stats(b),"cold_samples_ms":a,"warm_samples_ms":b}
    print(json.dumps({"profile":profile,"browser_latency":result,"definition":"compile edit/toggle-to-diagnostics; Run click-to-visible-output; fresh IDE session cold; OS cache unchanged; synthetic warm Run reuses exact source, warm edits are distinct"}),flush=True)


async def run(args):
    with browser(args.browser) as ws:
        # Bound the handshake explicitly; use websockets >=10.4 on Python 3.10+.
        conn = await asyncio.wait_for(websockets.connect(ws,max_size=2**20,close_timeout=1),timeout=5)
        try:
            page=Page(conn)
            if args.benchmark:
                for profile in (("plain","synthetic") if args.profile=="all" else (args.profile,)):
                    await benchmark(page,args.compiler,args.cold,args.warm,profile)
            else:
                await acceptance(page,args.compiler)
        finally:
            await asyncio.wait_for(conn.close(),timeout=5)


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--compiler",required=True)
    p.add_argument("--browser",default=shutil.which("chromium"))
    p.add_argument("--benchmark",action="store_true")
    p.add_argument("--profile",choices=("plain","synthetic","all"),default="plain")
    p.add_argument("--cold",type=int,default=3)
    p.add_argument("--warm",type=int,default=5)
    args=p.parse_args()
    if not args.browser or not (1<=args.cold<=10 and 1<=args.warm<=20):
        p.error("Chromium and bounded sample counts required")
    asyncio.run(run(args))


if __name__=="__main__":
    main()
