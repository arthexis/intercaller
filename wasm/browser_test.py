"""Actual browser acceptance against a static GET-only server."""
import asyncio
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import statistics
from pathlib import Path
import sys
import threading
import websockets
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tests"))
from ide_browser import browser, Page
import local_ide as ide

class Handler(SimpleHTTPRequestHandler):
    posts=0
    def do_POST(self):
        Handler.posts+=1
        self.send_error(405)
    def log_message(self,*args):
        pass

async def check(page,expected,output=None):
    await page.wait("Number(document.querySelector('#status').dataset.feedbackMs)",seconds=65)
    status=await page.js("document.querySelector('#status').textContent")
    diag=await page.js("document.querySelector('#diagnostics').textContent")
    assert status.startswith(expected),(status,diag)
    if output is not None:
        assert await page.output()==output,(status,diag,await page.output())
    return float(await page.js("document.querySelector('#status').dataset.feedbackMs"))

def distribution(samples):
    ordered=sorted(samples)
    return dict(n=len(ordered),p50_ms=round(statistics.median(ordered),2),
                p95_ms=ordered[math.ceil(.95*len(ordered))-1],max_ms=ordered[-1],
                samples_ms=samples)

async def run(page,url):
    await page.load(url)
    assert await page.js("""document.querySelector('a[href="./notices/index.html"]') !== null""")
    assert await page.js("""document.querySelector('a[href="./notices/c-intercal-COPYING.txt"]')
        && document.body.innerText.includes("No warranty. Redistribution permitted")""")
    await page.click("run")
    cold=await check(page,"completed","42\n")
    await page.click("run")
    warm=await check(page,"completed","42\n")
    assert await page.js("document.querySelector('#status').textContent.includes('reused executable')")
    await page.edit("DO WRITE IN .1\nPLEASE READ OUT .1\nDO GIVE UP\n")
    await page.js("document.querySelector('#stdin').value='17\\n'")
    await page.click("run")
    await check(page,"completed","17\n")
    await page.edit("DO .1 <- #2\nPLEASE DO .2 <- #3\nDO (1000) NEXT\nDO READ OUT .3\nDO GIVE UP\n")
    await page.click("run")
    await check(page,"completed","5\n")
    await page.edit("DO (4999) NEXT\nPLEASE DO GIVE UP\nDO GIVE UP\nDO GIVE UP\n")
    await page.click("compile")
    await check(page,"compile_failed")
    await page.edit(ide.STARTER)
    await page.click("auto")
    edit=await check(page,"compiled","")
    # Distinct warm edits must compile, not simply hit the exact-source cache.
    edits=[]
    for n in range(43,53):
        await page.edit(ide.STARTER.replace("#42",f"#{n}"))
        edits.append(await check(page,"compiled",""))
        assert not await page.js("document.querySelector('#status').textContent.includes('reused executable')")
    await page.click("auto")
    cached_runs=[]
    for _ in range(10):
        await page.click("run")
        cached_runs.append(await check(page,"completed","52\n"))
        assert await page.js("document.querySelector('#status').textContent.includes('reused executable')")
    await page.edit("DO (1) NEXT\nPLEASE DO GIVE UP\n(1) DO FORGET #1\nDO (1) NEXT\n")
    await page.click("compile")
    await check(page,"compiled")
    await page.click("run")
    await asyncio.sleep(.3)
    await page.click("stop")
    await check(page,"stopped")
    assert Handler.posts==0
    return dict(cold_run_ms=cold,cached_run_ms=warm,edit_ms=edit,
                distinct_warm_edits=distribution(edits),cached_warm_runs=distribution(cached_runs))
async def main(url,exe):
    with browser(exe) as ws_url:
        async with websockets.connect(ws_url,max_size=2**22) as ws:
            results=await run(Page(ws),url)
    # Fresh Chromium profiles, not just reloads with an HTTP cache.
    cold=[results["cold_run_ms"]]
    for _ in range(2):
        with browser(exe) as ws_url:
            async with websockets.connect(ws_url,max_size=2**22) as ws:
                page=Page(ws)
                await page.load(url)
                await page.click("run")
                cold.append(await check(page,"completed","42\n"))
    results["cold_browser_runs"]=distribution(cold)
    results["static_posts"]=Handler.posts
    assert Handler.posts==0
    print(json.dumps(results),flush=True)
with ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,directory=sys.argv[1])) as httpd:
    t=threading.Thread(target=httpd.serve_forever,daemon=True);t.start()
    try: asyncio.run(main("http://127.0.0.1:"+str(httpd.server_port)+"/",sys.argv[2]))
    finally: httpd.shutdown();t.join(3)
