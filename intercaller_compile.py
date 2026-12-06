"""CLI frontend for the same isolated native compiler used by the IDE."""
import argparse
import json
import os
from pathlib import Path
import secrets
import shutil
import local_ide as ide

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("--compiler", default=shutil.which("ick"))
    p.add_argument("--autoload-synthetic", action="store_true")
    p.add_argument("--run", action="store_true", help="explicitly execute after compilation")
    p.add_argument("--stdin", default="")
    args = p.parse_args()
    if os.getuid() == 0 or not args.compiler:
        p.exit(2, "Regular user and C-INTERCAL compiler required\n")
    try:
        with args.source.open("rb") as stream:
            source = stream.read(ide.MAX_SOURCE + 1).decode("utf-8")
        runner = ide.Runner(args.compiler)
        try:
            runner.preflight()
            result = runner.job({"id": secrets.token_hex(16), "source": source, "stdin": args.stdin,
                                 "mode": "run" if args.run else "compile",
                                 "profile": "synthetic" if args.autoload_synthetic else "plain"})
        finally:
            runner.close()
    except (OSError, ValueError, RuntimeError) as e:
        p.exit(2, f"Compilation unavailable: {e}\n")
    print(json.dumps(result))
    return 0 if result["status"] in ("compiled", "completed") else 1

if __name__ == "__main__":
    raise SystemExit(main())
