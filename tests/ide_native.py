"""Explicit isolated native IDE acceptance; never starts a persistent service."""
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
            # Check that only the synthetic job mount is visible and the net
            # namespace is distinct, without probing host/private data.
            code = ("import os,sys; assert not os.path.exists(sys.argv[1]);"
                    "assert os.stat('/proc/self/ns/net').st_ino!=int(sys.argv[2]);"
                    "assert os.environ['HOME']=='/tmp'; print('isolation passed')")
            result = ide.bounded(ide.sandbox_prefix(root, runner.mounts) +
                                 ["/usr/bin/python3","-I","-B","-c",code,str(marker),
                                  str(os.stat("/proc/self/ns/net").st_ino)], threading.Event(), 3)
            assert result["status"] == "finished" and result["exit_code"] == 0, result
            print(result["stdout"].strip())
    finally:
        runner.close()


if __name__ == "__main__":
    main()
