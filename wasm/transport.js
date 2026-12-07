let worker=null, current=null;
function cancelWorker(status){
    if(!current)return false;
    const {resolve,timeout}=current;
    current=null; clearTimeout(timeout); worker.terminate(); worker=null;
    resolve({status});
    return true;
}
async function post(path,data){
    if(path==="/stop")return {stopped:current?.id===data.id && cancelWorker("stopped")};
    if(path!=="/job" || current)throw new Error("Invalid worker request");
    if(!worker){
        worker=new Worker("./worker.mjs",{type:"module"});
        worker.onmessage=({data:message})=>{
            if(current?.id!==message.id)return;
            const {resolve,timeout}=current;current=null;clearTimeout(timeout);resolve(message.result);
        };
        worker.onerror=()=>cancelWorker("unavailable");
    }
    return new Promise(resolve=>{
        // First download/LLVM initialization can be substantial.
        const timeout=setTimeout(()=>cancelWorker("timeout"),60000);
        current={id:data.id,resolve,timeout};
        worker.postMessage(data);
    });
}
