"""Explicit native IDE acceptance; never starts a persistent service."""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import local_ide as ide


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--compiler", required=True)
    args = p.parse_args()
    runner = ide.Runner(args.compiler)
    runner.preflight()
    def job(source, stdin="", mode="run", profile="plain"):
        return runner.job(dict(id="a"*32, mode=mode, source=source, stdin=stdin, profile=profile))
    try:
        result = job(ide.STARTER)
        assert result["status"] == "completed" and result["run"]["stdout"] == "42\n", result
        print(json.dumps({"starter": "passed", "compile_ms": result["compile"]["elapsed_ms"],
                          "run_first_output_ms": result["run"]["first_output_ms"]}))
        result = job("DO WRITE IN .1\nPLEASE READ OUT .1\nDO GIVE UP\n", "17\n")
        assert result["status"] == "completed" and result["run"]["stdout"] == "17\n", result
        result = job(ide.DEMO_SOURCE, profile="synthetic")
        assert result["status"] == "completed" and result["run"]["stdout"] == "42\n0\n0\n", result
        result = job(ide.DEMO_SOURCE, mode="compile", profile="synthetic")
        assert result["status"] == "compiled" and result["run"] is None, result
        print("synthetic identity run and compile-only passed")
        assert result["bindings"] == [4800]
        if runner.toolchain:
            assert result["binding_cache_hit"] and result["artifact_cache_hit"], result
        import intercaller as ic
        f=ide.autoload.IDENTITY
        for value in (0,1,100,101,65535):
            actual=job(ide.DEMO_SOURCE.replace("#42", "#"+str(value)),profile="synthetic")
            status, output, detail=ic.dispatch(f,value,{"4800":ic.grant_for(f)})
            assert actual["status"]=="completed" and actual["run"]["stdout"]==f"{output}\n{status}\n{detail}\n",actual
            if runner.toolchain:
                assert actual["binding_cache_hit"] and not actual["artifact_cache_hit"],actual

        source=ide.DEMO_SOURCE.replace("DO .1 <- #42", "DO WRITE IN .1")
        compiled=job(source, mode="compile", profile="synthetic")
        assert compiled["status"]=="compiled" and not compiled["artifact_cache_hit"],compiled
        for value in (23,99):
            actual=job(source,stdin=f"{value}\n",profile="synthetic")
            assert actual["run"]["stdout"]==f"{value}\n0\n0\n",actual
            if runner.toolchain:
                assert actual["artifact_cache_hit"],actual
        if runner.toolchain:
            from unittest.mock import patch
            edited=ide.DEMO_SOURCE.replace("#42","#56")
            first=job(edited,mode="compile",profile="synthetic")
            assert first["status"]=="compiled" and set(first["helper_cache_hits"])=={"dispatch","binding"},first
            # A mismatched cached content key must cause recompilation.
            key,data=runner.helpers.items["binding"]
            runner.helpers.items["binding"]=(b"0"*64,data)
            second=job(edited.replace("#56","#57"),mode="compile",profile="synthetic")
            assert second["status"]=="compiled" and second["helper_cache_hits"]==["dispatch"],second
            assert runner.helpers.items["binding"][0]==key
            with patch.object(ide.autoload,"synthetic_registry",return_value=([],{})):
                denied=job(edited.replace("#56","#57"),profile="synthetic")
                assert denied["status"]=="binding_failed" and denied["run"] is None,denied
            assert not runner.helpers.items and runner.artifacts.data is None
            print("helper content mismatch, fresh authority and cache invalidation passed")
        print("exact source cache, changed source miss and fresh stdin passed")
        assert job(ide.DEMO_SOURCE, profile="plain")["status"] == "compile_failed"
        local = ("DO .1 <- #1\nPLEASE DO (4800) NEXT\nDO READ OUT .1\nDO GIVE UP\n"
                 "(4800) PLEASE DO .1 <- #42\nDO RESUME #1\n")
        for source, stdout in ((local, "42\n"), (ide.STARTER.replace("#42", "#4800"), "4800\n"),
                               (ide.STARTER, "42\n")):
            plain = job(source)
            auto = job(source, profile="synthetic")
            assert auto["status"] == plain["status"] == "completed", auto
            assert auto["bindings"] == [] and auto["run"]["stdout"] == plain["run"]["stdout"] == stdout, auto
        unknown = job(ide.DEMO_SOURCE.replace("(4800)", "(4801)"), profile="synthetic")
        assert unknown["status"] == "binding_failed" and "(4801)" in unknown["compile"]["stderr"], unknown
        split = job(ide.DEMO_SOURCE.replace("(4800) NEXT", "(4 8 0 0)\nNEXT"), profile="synthetic")
        assert split["status"] == "completed" and split["bindings"] == [4800], split
        ordinary = "DO .1 <- #2\nPLEASE DO .2 <- #3\nDO (1000) NEXT\nDO READ OUT .3\nDO GIVE UP\n"
        result = job(ordinary, profile="synthetic")
        assert result["status"] == "completed" and result["bindings"] == [] and result["run"]["stdout"] == "5\n", result
        mixed = ("DO .1 <- #2\nPLEASE DO .2 <- #3\nDO (1000) NEXT\nDO .1 <- .3\n"
                 "PLEASE DO (4800) NEXT\nDO READ OUT .8 + .9 + .10\nDO GIVE UP\n")
        result = job(mixed, profile="synthetic")
        assert result["status"] == "completed" and result["bindings"] == [4800] and result["run"]["stdout"] == "5\n0\n0\n", result
        missing = job(ide.DEMO_SOURCE.replace("DO .10 <- #99\n", "").replace(" + .10", ""), profile="synthetic")
        assert missing["status"] == "binding_failed" and ".10" in missing["compile"]["stderr"], missing
        comment = ide.STARTER + "DO NOTE unused (4800)\n"
        plain = job(comment)
        auto = job(comment, profile="synthetic")
        assert plain["status"] == auto["status"] == "completed" and auto["bindings"] == [], auto
        print("autoload disabled, local collision, literals, comment, unknown label, missing ABI registers, multiline NEXT and syslib differential passed")
        if runner.toolchain:
            from unittest.mock import patch
            for source, stdin in ((ide.DEMO_SOURCE,""), (mixed,""),
                    (ide.DEMO_SOURCE.replace("#42","#101"),""),
                    (ide.DEMO_SOURCE.replace("DO .1 <- #42","DO WRITE IN .1"),"27\n")):
                data=dict(id="c"*32, mode="run", source=source, stdin=stdin, profile="synthetic")
                fast=ide.Runner(args.compiler)
                slow=ide.Runner(args.compiler)
                try:
                    actual=fast.job(data)
                    with patch.object(ide,"synthetic_compile_command",
                            side_effect=lambda path,binding,root:[slow.ick,"-b","-e","program.i",binding]):
                        reference=slow.job(data)
                    assert actual["status"]==reference["status"]=="completed",(actual,reference)
                    assert actual["run"]["stdout"]==reference["run"]["stdout"],(actual,reference)
                    assert not actual["artifact_cache_hit"] and not reference["artifact_cache_hit"]
                finally:
                    fast.close(); slow.close()
            print("O0/O2 native differential passed")


        result = job(ide.STARTER, mode="compile")
        assert result["status"] == "compiled" and result["run"] is None
        result = job("DO (4999) NEXT\nPLEASE DO GIVE UP\nDO GIVE UP\nDO GIVE UP\n")
        assert result["status"] == "compile_failed", result
        print("stdin, compile-only and missing label diagnostics passed")
        loop = "DO (1) NEXT\nPLEASE DO GIVE UP\n(1) DO FORGET #1\nDO (1) NEXT\n"
        result = job(loop)
        assert result["status"] == "timeout", result
        result = []
        worker = threading.Thread(target=lambda: result.append(job(loop)))
        worker.start()
        try:
            deadline = time.monotonic()+2
            while runner.active is None and time.monotonic()<deadline:
                time.sleep(.01)
            assert runner.active is not None
            assert job(ide.STARTER)["status"] == "busy"
            assert not runner.stop("b"*32)
            assert runner.stop("a"*32)
        finally:
            worker.join(5)
        assert not worker.is_alive() and result[0]["status"] == "stopped", result
        print("timeout, concurrent job refusal and explicit Stop passed")
        with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as outside:
            marker = Path(outside)/"synthetic-marker"
            marker.write_text("fixture")
            code = ("import os,sys,resource; assert os.getcwd()==sys.argv[1];"
                    "assert open(sys.argv[2]).read()=='fixture';"
                    "assert os.stat('/proc/self/ns/net').st_ino==int(sys.argv[3]);"
                    "assert resource.getrlimit(resource.RLIMIT_AS)==(1073741824,1073741824);"
                    "assert resource.getrlimit(resource.RLIMIT_FSIZE)==(4194304,4194304);"
                    "print('native working directory and process limits passed')")
            result = ide.bounded(ide.native_prefix(root)+
                                 ["/usr/bin/python3","-I","-B","-c",code,root,str(marker),
                                  str(os.stat("/proc/self/ns/net").st_ino)], threading.Event(),3)
            assert result["status"]=="finished" and result["exit_code"]==0,result
            print(result["stdout"].strip())
        from concurrent.futures import ThreadPoolExecutor
        def parallel(value):
            other=ide.Runner(args.compiler)
            try:
                actual=other.job(dict(id="d"*32,mode="run",source=ide.DEMO_SOURCE.replace("#42",f"#{value}"),
                                      stdin="",profile="synthetic"))
                assert actual["status"]=="completed" and actual["run"]["stdout"]==f"{value}\n0\n0\n",actual
            finally:
                other.close()
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(parallel,(21,79,33,88)))
        print("concurrent native synthetic sessions passed")
    finally:
        runner.close()


if __name__ == "__main__":
    main()
