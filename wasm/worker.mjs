import createIck from "./ick.mjs";
import {compile} from "./vendor/browsercc/index.js";
import {WASI, File, OpenFile, ConsoleStdout} from "./vendor/wasi/index.js";

const MAX_OUTPUT=65536;
const utf8=new TextEncoder();
function capture(){
    let text="", size=0;
    const decoder=new TextDecoder();
    return {write(bytes){
        size+=bytes.byteLength;
        if(size>MAX_OUTPUT) throw new Error("Output limit exceeded");
        text+=decoder.decode(bytes,{stream:true});
    }, line(s){this.write(utf8.encode(s+"\n"));}, get(){return text+decoder.decode();}};
}
async function loadRuntime(){
    const files={};
    for(const file of ["abcess.h","fiddle.h","ick_lose.h","ick_bool.h","ick_ec.h","yuk.h","libick.a"]){
        const response=await fetch("./runtime/"+file);
        if(!response.ok) throw new Error("Missing runtime asset: "+file);
        files["/ick-runtime/"+file]=await response.arrayBuffer();
    }
    return files;
}
let runtime, cached;
function report(stdout,stderr,start,exit=0,first=null){
    return {status:"finished",exit_code:exit,stdout,stderr,elapsed_ms:performance.now()-start,first_output_ms:first};
}
async function job(data){
    const {source,stdin,mode,profile}=data;
    if(profile!=="plain" || !["compile","run"].includes(mode) ||
       typeof source!=="string" || !source || utf8.encode(source).length>65536 ||
       typeof stdin!=="string" || utf8.encode(stdin).length>16384 ||
       source.includes("\0") || stdin.includes("\0")) throw new Error("Invalid plain INTERCAL job");
    const begin=performance.now(), diag=capture();
    let module,hit=false,diagnostics;
    if(cached?.source===source){
        module=cached.module; diagnostics=cached.diagnostics; hit=true;
    }else{
        cached=null;
        const m=await createIck({noInitialRun:true,print:s=>diag.line(s),printErr:s=>diag.line(s)});
        m.FS.writeFile("/program.i",source);
        let code;
        try{code=m.callMain(["-b","-c","/program.i"]);}
        catch(e){if(typeof e.status!=="number")throw e; code=e.status;}
        if(code!==0) return {status:"compile_failed",compile:report("",diag.get(),begin,code)};
        const generated=m.FS.readFile("/program.c",{encoding:"utf8"});
        // A transient fetch failure must not poison later attempts in this worker.
        runtime??=loadRuntime().catch(error=>{runtime=null;throw error;});
        const result=await compile({source:generated,fileName:"program.c",
            flags:["--driver-mode=gcc","--target=wasm32-wasi","-std=gnu11","-O0","-fno-common","-fwasm-exceptions",
                "-mllvm","-wasm-enable-sjlj","-DICK_HAVE_STDINT_H=1","-I/ick-runtime",
                "-L/ick-runtime","-lick","-lsetjmp","-lwasi-emulated-signal","-Wl,--max-memory=268435456"],
            extraFiles:await runtime});
        if(result.compileOutput)diag.line(result.compileOutput);
        if(!result.module)return {status:"compile_failed",compile:report("",diag.get(),begin,1)};
        module=result.module;
        diagnostics=diag.get();
        cached={source,module,diagnostics};
    }
    const compilation=report("",diagnostics,begin);
    if(mode==="compile")return {status:"compiled",compile:compilation,artifact_cache_hit:hit};
    const start=performance.now(), stdout=capture(), stderr=capture();
    let first=null;
    const wasi=new WASI(["program","+wimpmode"],[],[
        new OpenFile(new File(utf8.encode(stdin))),
        new ConsoleStdout(bytes=>{first??=performance.now()-start;stdout.write(bytes);}),
        new ConsoleStdout(bytes=>stderr.write(bytes))]);
    const instance=await WebAssembly.instantiate(module,{wasi_snapshot_preview1:wasi.wasiImport});
    const exit=wasi.start(instance);
    return {status:exit===0?"completed":"run_failed",compile:compilation,
        run:report(stdout.get(),stderr.get(),start,exit,first),artifact_cache_hit:hit};
}
self.onmessage=async ({data})=>{
    try{self.postMessage({id:data.id,result:await job(data)});}
    catch(e){cached=null;self.postMessage({id:data.id,result:{status:"unavailable",
        compile:{stdout:"",stderr:String(e),elapsed_ms:0}}});}
};
