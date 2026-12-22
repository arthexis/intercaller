// Review-only: use the staged worker and actual compiler/runtime WASM in Node.
// Usage: node wasm/driver_probe.mjs STAGED_SITE browsercc-0.1.1.tgz
import assert from 'node:assert/strict';
import {execFileSync, spawnSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {cp, mkdtemp, readFile, rm, writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join, resolve} from 'node:path';
import {fileURLToPath, pathToFileURL} from 'node:url';

const args = process.argv.slice(2);
const cases = [
    ['output', 'DO .1 <- #42\nPLEASE READ OUT .1\nDO GIVE UP\n', '', '42\n'],
    ['input', 'DO WRITE IN .1\nPLEASE READ OUT .1\nDO GIVE UP\n', '17\n', '17\n'],
    ['NEXT', 'DO .1 <- #2\nPLEASE DO .2 <- #3\nDO (1000) NEXT\nDO READ OUT .3\nDO GIVE UP\n', '', '5\n'],
];

if (args[0] === '--child') {
    // Local files only; no production URL, browser, or native compiler RPC.
    const base = pathToFileURL(resolve(args[1]) + '/');
    globalThis.fetch = async input => {
        const url = new URL(typeof input === 'string' ? input : input.url ?? String(input), base);
        assert.equal(url.protocol, 'file:');
        const path = fileURLToPath(url);
        assert.ok(path.startsWith(fileURLToPath(base)));
        return new Response(await readFile(path), {headers: {'Content-Type': 'application/wasm'}});
    };
    let respond;
    globalThis.self = {postMessage(message) { respond(message.result); }};
    await import(new URL('worker.mjs', base));
    const shouldPass = args[2] === 'pass';
    for (const [id, source, stdin, expected] of cases) {
        const start = performance.now();
        const result = await new Promise(r => {
            respond = r;
            self.onmessage({data: {id, source, stdin, mode: 'run', profile: 'plain'}});
        });
        console.log(JSON.stringify({case: id, status: result.status,
            output: result.run?.stdout, compile_stderr: result.compile?.stderr,
            ms: Math.round(performance.now() - start)}));
        if (!shouldPass) {
            assert.equal(result.status, 'compile_failed');
            assert.match(result.compile.stderr, /invalid argument '-std=gnu11' not allowed with 'C\+\+'/);
            // Emscripten sets Node's exit code on the expected guest error.
            process.exitCode = 0;
            break;
        }
        assert.equal(result.status, 'completed');
        assert.equal(result.run.stdout, expected);
    }
} else {
    assert.equal(args.length, 2, 'Usage: node wasm/driver_probe.mjs STAGED_SITE browsercc-0.1.1.tgz');
    const [site, pack] = args.map(x => resolve(x));
    const digest = createHash('sha512').update(await readFile(pack)).digest('base64');
    assert.equal(digest, 'zKSm2b10XjqRBPkY67rS5FK+YgcXd5CH2GRVwyK2+f7EOQRmHR0IN2lQCvJZQfTytSFbwFmlIpZaxSMFcE+jxw==');
    const original = execFileSync('tar', ['-xOf', pack, 'package/dist/index.js'], {encoding: 'utf8'});
    const worker = await readFile(join(site, 'worker.mjs'), 'utf8');
    const marker = 'flags:["--target=wasm32-wasi"';
    assert.ok(worker.includes(marker), 'Unexpected worker flags');
    assert.equal(original.split('thisProgram: "clang++"').length - 1, 2);
    const dir = await mkdtemp(join(tmpdir(), 'ick-driver-probe-'));
    try {
        await cp(site, dir, {recursive: true});
        for (const file of ['clang.wasm', 'lld.wasm', 'sysroot.tar']) {
            const expected = execFileSync('tar', ['-xOf', pack, 'package/dist/' + file], {maxBuffer: 64*1024*1024});
            assert.deepEqual(await readFile(join(dir, 'vendor/browsercc', file)), expected, file);
        }
        for (const [name, flag, patched, shouldPass] of [
            ['patched-clang', '', true, true],
            ['original-clang++', '', false, false],
            ['original-x-c', '"-x","c",', false, false],
            ['original-driver-mode-gcc', '"--driver-mode=gcc",', false, true],
        ]) {
            await writeFile(join(dir, 'worker.mjs'), worker.replace(marker, 'flags:[' + flag + '"--target=wasm32-wasi"'));
            await writeFile(join(dir, 'vendor/browsercc/index.js'),
                patched ? original.replaceAll('thisProgram: "clang++"', 'thisProgram: "clang"') : original);
            console.log(name);
            const run = spawnSync(process.execPath, [fileURLToPath(import.meta.url), '--child', dir, shouldPass?'pass':'fail'], {
                stdio: 'inherit', timeout: 60000,
            });
            assert.equal(run.status, 0, name);
        }
    } finally {
        await rm(dir, {recursive: true, force: true});
    }
}
