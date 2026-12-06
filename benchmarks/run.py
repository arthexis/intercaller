"""Run correctness-checked, Linux-only process benchmarks."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import time

from ick_source import source

ROOT = Path(__file__).resolve().parents[1]
SMOKE = dict(startup=1, arithmetic=100, arrays=100, stash=20,
             alias=100, dispatch=2, sieve=256)
FULL = dict(startup=1, arithmetic=20000, arrays=20000, stash=5000,
            alias=20000, dispatch=20, sieve=65536)

def expected(case, n):
    if case == "startup":
        return b""
    if case == "sieve":
        # Independent trial-division oracle, not the benchmark algorithm.
        return "".join(f"{p}\n" for p in range(2, n)
                       if all(p % d for d in range(2, math.isqrt(p)+1))).encode()
    value = dict(arithmetic=3*n, arrays=n*(n+1)//2, stash=7*n,
                 alias=n, dispatch=42*n)[case] & 65535
    return (f"{value}\n" + ("0\n0\n" if case == "dispatch" else "")).encode()

def run(cmd, cwd, timeout, measure):
    # Small native parent avoids inheriting the benchmark runner's RSS floor.
    metrics = cwd / "metrics.json"
    metrics.unlink(missing_ok=True)
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        proc = subprocess.Popen([str(measure), str(metrics), *cmd], cwd=cwd,
                                stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                                start_new_session=True)
        try:
            proc.wait(timeout=timeout)
        except BaseException:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            raise
        out.seek(0)
        err.seek(0)
        stdout, stderr = out.read(), err.read()
        if proc.returncode:
            raise RuntimeError(f"{cmd}: {proc.returncode}: {stderr.decode(errors='replace')}")
        return stdout, json.loads(metrics.read_text())

def compile_command(cmd, cwd):
    start = time.perf_counter_ns()
    result = subprocess.run(cmd, cwd=cwd, timeout=60,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode:
        raise RuntimeError(f"compile {cmd}: {result.stderr.decode(errors='replace')}")
    return time.perf_counter_ns() - start

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--smoke", action="store_true")
    p.add_argument("--optimizations", action="store_true", help="include stock -O, -f and -Of builds")
    p.add_argument("--repeats", type=int)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--ick", default="ick")
    p.add_argument("--cc", default="gcc")
    p.add_argument("--case", choices=FULL, action="append")
    args = p.parse_args()
    repeats = args.repeats if args.repeats is not None else (1 if args.smoke else 3)
    if not 1 <= repeats <= 15:
        p.error("repeats must be 1..15")
    ick, cc = (str(Path(shutil.which(x) or x).resolve()) for x in (args.ick, args.cc))
    sizes = SMOKE if args.smoke else FULL
    cases = args.case or list(sizes)
    report = {"schema": 3, "optimizations": args.optimizations, "mode": "smoke" if args.smoke else "full",
              "repeats": repeats, "platform": platform.platform(), "machine": platform.machine(),
              "cpu_count": os.cpu_count(), "load_average": os.getloadavg(),
              "cpu_model": subprocess.check_output(["lscpu"], text=True).split("Model name:")[-1].splitlines()[0].strip(),
              "python": sys.version, "cc": subprocess.check_output([cc, "--version"], text=True).splitlines()[0],
              "ick_sha256": hashlib.sha256(Path(ick).read_bytes()).hexdigest(),
              "revision": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
              "results": []}
    with tempfile.TemporaryDirectory(prefix="intercaller-benchmark-") as tmp:
        d = Path(tmp)
        measure = d / "measure"
        compile_command([cc, "-O2", "-std=c11", str(ROOT/"benchmarks/measure.c"), "-o", str(measure)], d)
        c = d / "baseline"
        c_build = compile_command([cc, "-O2", "-std=c11", str(ROOT/"benchmarks/baseline.c"), "-o", str(c)], d)
        for case in cases:
            n = sizes[case]
            oracle = expected(case, n)
            i = d / (case+".i")
            i.write_text(source(case, n))
            build = compile_command([ick, "-b", i.name], d)
            commands = [
                ("c", [str(c), case, str(n)], c_build, c.stat().st_size),
                ("cpython", [sys.executable, str(ROOT/"benchmarks/baseline.py"), case, str(n)], None, None),
                ("stock-ick", [str(i.with_suffix("")), "+wimpmode"], build, i.with_suffix("").stat().st_size),
            ]
            if args.optimizations:
                for flag in ("-O", "-f", "-Of"):
                    opt = d / (case + flag + ".i")
                    opt.write_text(source(case, n))
                    opt_build = compile_command([ick, "-b", flag, opt.name], d)
                    exe = opt.with_suffix("")
                    commands.append(("stock-ick"+flag, [str(exe), "+wimpmode"], opt_build, exe.stat().st_size))
            if case == "dispatch":
                sys.path.insert(0, str(ROOT))
                import intercaller as ic
                functions = ic.registry([str(ROOT/"providers/demo.json")])
                policy = d/"policy.json"
                policy.write_text(json.dumps({"version": 1, "grants": {str(f["label"]): ic.grant_for(f) for f in functions}}))
                binding = d/"bindings.c"
                binding.write_text(ic.generate(functions, policy))
                ext = d/"extension.i"
                ext.write_text(source(case, n, extension=True))
                ext_build = compile_command([ick, "-b", "-e", ext.name, binding.name], d)
                commands.append(("intercaller", [str(ext.with_suffix("")), "+wimpmode"], ext_build, ext.with_suffix("").stat().st_size))
                direct = d/"direct.i"
                direct.write_text(source(case, n, extension=True))
                direct_binding = d/"direct-bindings.c"
                direct_binding.write_text(ic.generate(functions, policy, persistent=True))
                direct_build = compile_command([ick, "-b", "-e", direct.name, direct_binding.name], d)
                exe = direct.with_suffix("")
                commands.append(("intercaller-persistent", [sys.executable, str(ROOT/"session_runtime.py"),
                    "--persistent", "--manifest", str(ROOT/"providers/demo.json"),
                    "--policy", str(policy), "--", str(exe), "+wimpmode"], direct_build, exe.stat().st_size))
            samples = {name: [] for name, *_ in commands}
            # Rotate starting implementation to limit fixed ordering effects.
            for r in range(repeats):
                for name, command, _, _ in commands[r % len(commands):]+commands[:r % len(commands)]:
                    output, sample = run(command, d, 30, measure)
                    if output != oracle:
                        raise RuntimeError(f"{case}/{name}: output mismatch: {output[:100]!r} vs {oracle[:100]!r}")
                    samples[name].append(sample)
            for name, _, compile_ns, executable_bytes in commands:
                rows = samples[name]
                report["results"].append(dict(case=case, implementation=name, size=n,
                    output_sha256=hashlib.sha256(oracle).hexdigest(), output_lines=len(oracle.splitlines()),
                    compile_ns=compile_ns, executable_bytes=executable_bytes, samples=rows,
                    median_wall_ns=int(statistics.median(x["wall_ns"] for x in rows)),
                    median_max_rss_kib=int(statistics.median(x["max_rss_kib"] for x in rows))))
                print(case, name, report["results"][-1]["median_wall_ns"], flush=True)
    args.output.write_text(json.dumps(report, indent=2)+"\n")

if __name__ == "__main__":
    main()

