// Isolated worker contract: cache diagnostics, fresh guests and retry after fetch failure.
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import vm from 'node:vm';

let source = await readFile(new URL('./worker.mjs', import.meta.url), 'utf8');
source = source.replace(/^import .*;\n/gm, '');
let compiles=0, instances=0, fetches=0, failFetch=false, response;
const context={TextEncoder, TextDecoder, performance, console,
  createIck: async ({printErr})=>({FS:{writeFile(){},readFile(){return 'generated C';}},
    callMain(){printErr('compiler diagnostic'); return 0;}}),
  compile: async ({flags})=>{assert.equal(flags[0],"--driver-mode=gcc");compiles++; return {module:{},compileOutput:'link diagnostic'};},
  fetch: async ()=>{fetches++; if(failFetch){failFetch=false; throw Error('temporary fetch error');}
    return {ok:true,arrayBuffer:async()=>new ArrayBuffer(0)};},
  WASI: class {constructor(){this.wasiImport={};} start(){return 0;}},
  File: class {}, OpenFile: class {}, ConsoleStdout: class {},
  WebAssembly:{instantiate:async()=>{instances++;return {};}},
  self:{postMessage:value=>{response=value.result;}}};
vm.runInNewContext(`{${source}}`,context);
async function job(text,mode='run'){
  await context.self.onmessage({data:{id:1,source:text,stdin:'',mode,profile:'plain'}});
  return response;
}
let first=await job('source');
let second=await job('source');
assert.equal(first.status,'completed');
assert.equal(second.artifact_cache_hit,true);
assert.equal(second.compile.stderr,first.compile.stderr);
assert.match(second.compile.stderr,/compiler diagnostic/);
assert.match(second.compile.stderr,/link diagnostic/);
assert.equal(compiles,1);
assert.equal(instances,2);
await job('edited');
assert.equal(compiles,2);
// Fresh worker state for a failed initial runtime download.
vm.runInNewContext(`{${source}}`,context);
failFetch=true;
assert.equal((await job('retry')).status,'unavailable');
const count=fetches;
assert.equal((await job('retry')).status,'completed');
assert.ok(fetches>count);
console.log('worker cache and runtime retry contracts passed');
