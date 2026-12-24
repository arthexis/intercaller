"""Reuse the native editor page, changing only its execution transport."""
import html
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import local_ide

out=Path(sys.argv[1])
out.mkdir(parents=True,exist_ok=True)
page=local_ide.PAGE
start=page.index("async function post(path, data){")
end=page.index("async function start(mode, automatic=false){",start)
page=page[:start]+(ROOT/"wasm/transport.js").read_text()+"\n"+page[end:]
page=page.replace("Native INTERCAL · trusted local source only · no live providers",
                  'WebAssembly prototype · entirely local to this browser · plain INTERCAL · '
                  '<a href="./notices/index.html">Licenses and credits</a>')
page=page.replace('<option value="synthetic">Autoload synthetic extensions</option>','')
page=page.replace('<button id="demo">Load identity example</button>',
                  '<button id="demo" hidden>Load identity example</button>')
page=page.replace("120 ms synthetic / 250 ms plain","250 ms plain")
page=page.replace("STARTER",html.escape(local_ide.STARTER))
page=page.replace("DEMO_JSON",json.dumps(local_ide.DEMO_SOURCE).replace("<","\\u003c"))
page=page.replace("TOKEN","unused").replace(' nonce="NONCE"','')
page,script=page.split("<script>",1)
script,tail=script.split("</script>",1)
page+='<script src="./ide.js" defer></script>'+tail
(out/"index.html").write_text(page,encoding="utf-8")
(out/"ide.js").write_text(script,encoding="utf-8")
(out/"worker.mjs").write_text((ROOT/"wasm/worker.mjs").read_text(),encoding="utf-8")
