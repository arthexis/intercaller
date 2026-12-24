"""Linux build supervisor. Only private, identity-checked jobs can be collected."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import subprocess
import sys
import time
import uuid

NAME = re.compile(r"job-[0-9a-f]{32}")
DAY = 86400
LIMIT = 8 * 1024**3


def private(path):
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
            or info.st_mode & 0o077 or path.resolve() != path):
        raise ValueError(f"unsafe workspace: {path}")
    return info


def root():
    base = Path(os.environ.get("RUNNER_TEMP", "/tmp"))
    if not base.is_absolute() or base.resolve(strict=True) != base:
        raise ValueError("expected canonical absolute temporary parent")
    info = base.stat()
    if info.st_uid not in (0, os.getuid()) or (info.st_mode & 0o022 and not info.st_mode & stat.S_ISVTX):
        raise ValueError("untrusted temporary parent")
    path = base / f"intercaller-build-{os.getuid()}"
    if path == Path.home().resolve() or any((p / ".git").exists() for p in [path, *path.parents]):
        raise ValueError("home or checkout")
    path.mkdir(mode=0o700, exist_ok=True)
    private(path)
    return path


def identity(job):
    info = private(job)
    return f"intercaller-v1 {job.name} {info.st_dev} {info.st_ino}\n"


def owned(job, fd):
    marker = job / ".owner"
    info = marker.lstat()
    return (NAME.fullmatch(job.name) and os.path.samestat(private(job), os.fstat(fd))
            and stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and info.st_uid == os.getuid() and info.st_size < 256
            and marker.read_text() == identity(job))


def measure(job, *, deleting=False):
    total = 0
    for folder, dirs, files in os.walk(job):
        for name in dirs + files:
            path = Path(folder) / name
            try:
                entry = path.lstat()
            except FileNotFoundError:
                continue
            if deleting and (name == ".git" or
                             (stat.S_ISDIR(entry.st_mode) and os.path.ismount(path))):
                raise ValueError(f"protected tree: {path}")
            if stat.S_ISREG(entry.st_mode):
                total += entry.st_size
    return total


def remove(job, fd):
    if not shutil.rmtree.avoids_symlink_attacks or not owned(job, fd):
        raise ValueError("workspace identity changed")
    measure(job, deleting=True)
    shutil.rmtree(job)


def collect(parent, age=DAY, budget=LIMIT):
    # Newest inactive jobs get first claim on the retention budget.
    entries = []
    for job in parent.iterdir():
        if NAME.fullmatch(job.name) and not job.is_symlink():
            try:
                entries.append((job.lstat().st_mtime, job))
            except FileNotFoundError:
                pass
    for modified, job in sorted(entries, reverse=True):
        try:
            fd = os.open(job, os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                if not owned(job, fd):
                    continue
                size = measure(job)
                if time.time() - modified >= age or size > budget:
                    remove(job, fd)
                else:
                    budget -= size
            finally:
                os.close(fd)
        except (OSError, ValueError):
            continue  # Active, unrecognized, protected or already gone.


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def export(stage, destination):
    private(stage)
    files = {}
    for path in sorted(stage.rglob("*")):
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError("unsafe result")
        if path.is_file():
            name = path.relative_to(stage).as_posix()
            if name == "SHA256SUMS" or any(c in name for c in "\r\n\\"):
                raise ValueError("invalid result name")
            files[name] = digest(path)
    if not files:
        raise ValueError("empty result")
    destination.mkdir(mode=0o700)
    for name, expected in files.items():
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with (stage / name).open("rb") as src, target.open("xb") as dst:
            shutil.copyfileobj(src, dst, 1024 * 1024)
        target.chmod((stage / name).stat().st_mode & 0o755)
        if digest(target) != expected:
            raise ValueError(f"verification failed: {name}")
    with (destination / "SHA256SUMS").open("x") as receipt:
        for name, expected in files.items():
            receipt.write(f"{expected}  {name}\n")


def run(parent, command, output, keep):
    if output:
        output = output.absolute()
        if (output.resolve() != output or output.exists() or output.is_symlink()
                or output.is_relative_to(parent) or not output.parent.is_dir()):
            raise ValueError("expected a new output directory outside scratch")
    cancelled = 0

    def cancel(signum, frame):
        nonlocal cancelled
        cancelled = signum

    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, cancel)
    job = parent / ("job-" + uuid.uuid4().hex)
    job.mkdir(mode=0o700)
    fd = os.open(job, os.O_DIRECTORY | os.O_NOFOLLOW)
    peak = 0
    status = 1
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        (job / ".owner").write_text(identity(job))
        stage = job / "result"
        stage.mkdir(mode=0o700)
        home = job / "home"
        home.mkdir()
        env = dict(os.environ, HOME=str(home), RUNNER_TEMP=str(job), TMPDIR=str(job),
                   TMP=str(job), TEMP=str(job), INTERCALLER_RESULT=str(stage),
                   XDG_CACHE_HOME=str(job / "cache"), PIP_NO_CACHE_DIR="1",
                   npm_config_cache=str(job / "npm"), EM_CACHE=str(job / "em-cache"),
                   CCACHE_DISABLE="1", PYTHONDONTWRITEBYTECODE="1")
        proc = subprocess.Popen(command, env=env, start_new_session=True, pass_fds=(fd,))
        try:
            while proc.poll() is None and not cancelled:
                peak = max(peak, measure(job))
                try:
                    proc.wait(timeout=0.5)
                except subprocess.TimeoutExpired:
                    pass
        finally:
            # Stop descendants before reclaiming their working directory.
            try:
                os.killpg(proc.pid, signal.SIGTERM)
                time.sleep(0.2)
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()
        if not cancelled and proc.returncode == 0 and output:
            export(stage, output)
        status = 128 + cancelled if cancelled else proc.returncode
        return status
    finally:
        try:
            size = measure(job)
            if keep and size <= LIMIT:
                os.utime(job, None)
                print(f"Retained {job}", file=sys.stderr)
            else:
                remove(job, fd)
            print(json.dumps(dict(peak_sampled_bytes=max(peak, size),
                                  remaining_bytes=measure(job), status=status)), file=sys.stderr)
        finally:
            os.close(fd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep", action="store_true")
    parser.add_argument("--collect", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    parent = root()
    collect(parent)
    if args.collect:
        return 0
    if args.command[:1] != ["--"] or len(args.command) < 2:
        parser.error("expected -- COMMAND ...")
    return run(parent, args.command[1:], args.output, args.keep)


if __name__ == "__main__":
    sys.exit(main())
