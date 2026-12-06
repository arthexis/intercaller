#!/usr/bin/env python3
"""Operator-only P4d bearer transfer. Not part of the installed MCP runtime.

Default is inert. Real issuance is a one-shot, separately approved operation.
All subprocess output is private; only validated nonsecret receipts escape.
"""
import argparse
import base64
import contextlib
import errno
import fcntl
import json
import os
from pathlib import Path
import pty
import re
import resource
import secrets
import select
import shlex
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import time

SCOPE = "gway:read"
LIFETIME = 86400
APPROVAL = "P4D-ONE-24H-READ-NO-PRIOR-BEARER"
POLICY = Path("/etc/intercaller/p4d-policy.json")
REMOTE = Path("/var/lib/intercaller-p4d")
DEST = "watchtower-read.bearer"
RECEIPT = "p4d-issuance.json"
KEY = re.compile(rb"gwr_([0-9a-f]{24})_[A-Za-z0-9_-]{43}\Z")
ATTEMPT = re.compile(r"[0-9a-f]{32}\Z")
PUBLIC_ID = re.compile(r"[0-9a-f]{24}\Z")
WARNING = b"Save the credential securely; this value will not be shown again."
RSA = ["/usr/bin/openssl", "pkeyutl"]
OAEP = ["-pkeyopt", "rsa_padding_mode:oaep", "-pkeyopt", "rsa_oaep_md:sha256",
        "-pkeyopt", "rsa_mgf1_md:sha256"]
SSH = ["/usr/bin/ssh", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
       "-o", "UpdateHostKeys=no", "-o", "ConnectTimeout=4", "watchtower"]
ISSUER = ["/usr/local/bin/gway-remote", "bearer", "issue", "--scope", SCOPE, "--days", "1"]
MOCK = ["/usr/bin/python3", "-I", "-B", "-c",
        "import sys,secrets; assert sys.stdin.isatty() and sys.stdout.isatty(); "
        "print('gwr_'+secrets.token_hex(12)+'_'+secrets.token_urlsafe(32)); "
        "print('Save the credential securely; this value will not be shown again.',file=sys.stderr)"]


def require(ok):
    if not ok:
        raise ValueError("transfer validation failed")


def authorized_local_path():
    """Load explicit administrator-owned policy; no caller override or default."""
    for parent in reversed(POLICY.parents):
        st = parent.lstat()
        require(stat.S_ISDIR(st.st_mode) and st.st_uid == 0 and not st.st_mode & 0o022)
    fd = os.open(POLICY, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        st = os.fstat(fd)
        require(stat.S_ISREG(st.st_mode) and st.st_uid == 0 and
                stat.S_IMODE(st.st_mode) in (0o644, 0o640, 0o444) and st.st_nlink == 1)
        data = stream.read(4097)
    require(len(data) <= 4096)
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result)
            result[key] = value
        return result
    policy = json.loads(data, object_pairs_hook=unique)
    return validate_local_policy(policy, os.getuid(), Path.home(), socket.gethostname())


def validate_local_policy(policy, uid, home, hostname):
    require(type(policy) is dict and set(policy) == {"uid", "home", "hostname"})
    require(type(policy["uid"]) is int and policy["uid"] > 0 and policy["uid"] == uid)
    require(type(policy["home"]) is str and Path(policy["home"]).is_absolute()
            and str(home) == policy["home"] and ".." not in home.parts)
    require(type(policy["hostname"]) is str and
            re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]{0,252}", policy["hostname"])
            and policy["hostname"] == hostname)
    return home / ".config/intercaller/private"


def private_dir(path):
    st = path.lstat()
    require(stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid() and
            stat.S_IMODE(st.st_mode) == 0o700)


def real_dir(path, create=False):
    """Only call for fixed production paths. Check every ancestor, no symlinks."""
    require(path.is_absolute())
    for p in reversed([path, *path.parents]):
        try:
            st = p.lstat()
        except FileNotFoundError:
            if not create:
                return False
            p.mkdir(mode=0o700)
            syncdir(p.parent)
            st = p.lstat()
        require(stat.S_ISDIR(st.st_mode) and st.st_uid in (0, os.getuid()) and not st.st_mode & 0o022)
    private_dir(path)
    return True


def syncdir(path):
    f = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(f)
    finally:
        os.close(f)


@contextlib.contextmanager
def locked(path):
    private_dir(path)
    f = os.open(path / "issuance.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        st = os.fstat(f)
        require(stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and
                st.st_nlink == 1 and stat.S_IMODE(st.st_mode) == 0o600)
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(f)


def validate_receipt(r):
    common = {"version", "attempt", "kind", "scope", "lifetime_s", "started_at", "state"}
    require(type(r) is dict and type(r.get("version")) is int and r["version"] == 1 and
            type(r.get("attempt")) is str and ATTEMPT.fullmatch(r["attempt"]) and
            r.get("kind") in ("synthetic", "real") and r.get("scope") == SCOPE and
            r.get("lifetime_s") == LIFETIME and type(r.get("started_at")) is int and
            r["started_at"] > 0)
    if r.get("state") == "attempting":
        require(set(r) == common)
    else:
        require(r.get("state") in ("issued", "stored") and
                set(r) == common | {"key_id", "observed_at", "safe_until"} and
                type(r["key_id"]) is str and PUBLIC_ID.fullmatch(r["key_id"]) and
                type(r["observed_at"]) is int and r["observed_at"] >= r["started_at"] and
                type(r["safe_until"]) is int and r["safe_until"] == r["started_at"] + LIFETIME)
    return r


def read_receipt(path):
    private_dir(path)
    try:
        f = os.open(path / RECEIPT, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(f, "rb") as inp:
        st = os.fstat(inp.fileno())
        require(stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and
                st.st_nlink == 1 and stat.S_IMODE(st.st_mode) == 0o600 and st.st_size <= 4096)
        return validate_receipt(json.loads(inp.read(4097)))


def write_receipt(path, r, *, create=False):
    validate_receipt(r)
    private_dir(path)
    target = path / RECEIPT
    previous = read_receipt(path)
    if create and previous is not None:
        raise FileExistsError("prior issuance attempt")
    if not create:
        require(previous is not None and previous["attempt"] == r["attempt"] and
                previous["kind"] == r["kind"] and
                (previous["state"], r["state"]) in (("attempting", "issued"), ("issued", "stored")))
    f, tmp = tempfile.mkstemp(prefix=".receipt-", dir=path)
    try:
        with os.fdopen(f, "wb") as out:
            out.write(json.dumps(r, sort_keys=True).encode("ascii") + b"\n")
            out.flush()
            os.fsync(out.fileno())
        if create:
            os.link(tmp, target, follow_symlinks=False)
            os.unlink(tmp)
        else:
            os.replace(tmp, target)
        syncdir(path)
    finally:
        if os.path.lexists(tmp):
            os.unlink(tmp)


def begin(path, attempt, kind):
    r = dict(version=1, attempt=attempt, kind=kind, scope=SCOPE,
             lifetime_s=LIFETIME, started_at=int(time.time()), state="attempting")
    write_receipt(path, r, create=True)
    return r


def run(args, data=None, *, seconds=5, fds=()):
    # Only fixed commands or pinned SSH; never propagate exception text or stderr.
    p = subprocess.run(args, input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       timeout=seconds, check=False, pass_fds=fds)
    require(p.returncode == 0 and len(p.stdout) <= 16384 and len(p.stderr) <= 16384)
    return p.stdout


@contextlib.contextmanager
def memfile(data):
    f = os.memfd_create("intercaller-ephemeral", os.MFD_CLOEXEC)
    try:
        os.write(f, data)
        os.lseek(f, 0, os.SEEK_SET)
        yield f
    finally:
        os.close(f)


def crypt(data, key, *, encrypt):
    with memfile(key) as f:
        mode = ["-encrypt", "-pubin"] if encrypt else ["-decrypt"]
        return run(RSA + mode + ["-inkey", "/proc/self/fd/" + str(f)] + OAEP,
                   data, fds=(f,))


def issue_pty(command, seconds=7):
    """Private PTY; consume output in memory only. No shell or sudo IO log."""
    master, slave = pty.openpty()
    process = None
    try:
        process = subprocess.Popen(command, stdin=slave, stdout=slave, stderr=slave,
                                   close_fds=True, env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"})
        os.close(slave)
        slave = None
        deadline = time.monotonic() + seconds
        buf = b""
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([master], [], [], remaining)[0]:
                raise TimeoutError("private issuer timeout")
            try:
                chunk = os.read(master, 1024)
            except OSError as e:
                if e.errno == errno.EIO:
                    break
                raise
            if not chunk:
                break
            buf += chunk
            require(len(buf) <= 2048)
        require(process.wait(timeout=max(0.1, deadline-time.monotonic())) == 0)
        lines = buf.splitlines()
        require(len(lines) == 2 and KEY.fullmatch(lines[0]) and lines[1] == WARNING)
        return lines[0]
    finally:
        if process is not None and process.poll() is None:
            process.kill()
            process.wait(timeout=2)
        os.close(master)
        if slave is not None:
            os.close(slave)


def remote_issue(path, attempt, kind, public, issuer=issue_pty, encryptor=crypt):
    # Verify public key before beginning irreversible issuance.
    require(0 < len(public) <= 8192 and public.startswith(b"-----BEGIN PUBLIC KEY-----"))
    require(len(crypt(b"public-key-preflight", public, encrypt=True)) == 256)
    with locked(path):
        r = begin(path, attempt, kind)
        token = issuer(MOCK if kind == "synthetic" else ISSUER)
        match = KEY.fullmatch(token)
        require(match is not None)
        r.update(state="issued", key_id=match[1].decode("ascii"),
                 observed_at=int(time.time()), safe_until=r["started_at"] + LIFETIME)
        # Durable key ID before encrypting or sending any response.
        write_receipt(path, r)
        cipher = encryptor(token, public, encrypt=True)
        require(len(cipher) == 256)
        return {"receipt": r, "ciphertext": base64.b64encode(cipher).decode("ascii")}


def remote_request(operation, attempt, data=b""):
    require(operation in ("synthetic", "issue", "status") and ATTEMPT.fullmatch(attempt))
    source = Path(__file__).read_text(encoding="utf-8")
    cmd = ["sudo", "-n", "/usr/bin/python3", "-I", "-B", "-c", source,
           "--remote", operation, attempt]
    raw = run(SSH + [shlex.join(cmd)], data, seconds=23)
    return json.loads(raw)


def receive(path, kind, attempt, exchange=remote_request, store=None):
    # The local receipt is committed before any potentially issuing request.
    if store is None:
        from credential_store import store
    with locked(path):
        require(not os.path.lexists(path / DEST))
        if read_receipt(path) is not None:
            raise FileExistsError("prior issuance attempt")
        private = run(["/usr/bin/openssl", "genpkey", "-algorithm", "RSA",
                       "-pkeyopt", "rsa_keygen_bits:2048"])
        public = run(["/usr/bin/openssl", "pkey", "-pubout"], private)
        begin(path, attempt, kind)
        envelope = exchange("synthetic" if kind == "synthetic" else "issue", attempt, public)
        require(type(envelope) is dict and set(envelope) == {"receipt", "ciphertext"})
        r = validate_receipt(envelope["receipt"])
        require(r["state"] == "issued" and r["kind"] == kind and r["attempt"] == attempt)
        require(int(time.time()) < r["safe_until"])
        ciphertext = base64.b64decode(envelope["ciphertext"], validate=True)
        require(len(ciphertext) == 256)
        # Retain public revocation ID even if decryption/storage later fails.
        write_receipt(path, r)
        token = crypt(ciphertext, private, encrypt=False)
        match = KEY.fullmatch(token)
        require(match is not None and match[1].decode("ascii") == r["key_id"])
        store(path / DEST, token.decode("ascii"))
        require(destination_state(path) == "private_regular")
        r["state"] = "stored"
        write_receipt(path, r)
        return r


def destination_state(path):
    try:
        st = (path / DEST).lstat()
    except FileNotFoundError:
        return "absent"
    return ("private_regular" if stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid()
            and st.st_nlink == 1 and stat.S_IMODE(st.st_mode) == 0o600 else "unsafe")


def reconciliation(local, remote, dest):
    if local is None and remote is None and dest == "absent":
        return "not_attempted"
    if (local and remote and local["state"] == "stored" and remote["state"] == "issued"
            and {**local, "state": "issued"} == remote and dest == "private_regular"):
        return "stored_metadata_confirmed"
    if remote and remote["state"] == "issued":
        return "issued_not_confirmed_stored_revoke_or_reconcile"
    return "uncertain_stop_no_retry"


def remote_main(op, attempt):
    require(os.getuid() == 0 and ATTEMPT.fullmatch(attempt))
    if op == "status":
        r = read_receipt(REMOTE) if real_dir(REMOTE) else None
        return {"receipt": r}
    public = sys.stdin.buffer.read(8193)
    if op == "synthetic":
        with tempfile.TemporaryDirectory(prefix="p4d-remote-synthetic-") as name:
            p = Path(name)
            result = remote_issue(p, attempt, "synthetic", public)
            try:
                remote_issue(p, attempt, "synthetic", public)
            except FileExistsError:
                pass
            else:
                raise ValueError("duplicate issuance not blocked")
            return result
    require(op == "issue")
    real_dir(REMOTE, create=True)
    return remote_issue(REMOTE, attempt, "real", public)


def main():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--synthetic-ssh", action="store_true")
    g.add_argument("--status", action="store_true")
    g.add_argument("--issue-real", metavar="APPROVAL")
    g.add_argument("--remote", nargs=2, metavar=("OPERATION", "ATTEMPT"))
    a = p.parse_args()
    try:
        if a.remote:
            def expired(_signal, _frame):
                raise TimeoutError("remote transfer deadline")
            signal.signal(signal.SIGALRM, expired)
            signal.alarm(20)
            try:
                result = remote_main(*a.remote)
            finally:
                signal.alarm(0)
        elif a.synthetic_ssh:
            with tempfile.TemporaryDirectory(prefix="p4d-local-synthetic-") as name:
                path = Path(name)
                r = receive(path, "synthetic", secrets.token_hex(16))
                require(r["state"] == "stored")
                require(destination_state(path) == "private_regular")
                result = {"synthetic": "passed", "duplicate_remote": "denied", "stored": True}
        else:
            local_path = authorized_local_path()
            if a.status:
                local = read_receipt(local_path) if real_dir(local_path) else None
                dest = destination_state(local_path) if real_dir(local_path) else "absent"
                response = remote_request("status", secrets.token_hex(16))
                require(type(response) is dict and set(response) == {"receipt"})
                remote = validate_receipt(response["receipt"]) if response["receipt"] is not None else None
                result = {"local": local, "remote": remote, "destination": dest,
                          "reconciliation": reconciliation(local, remote, dest)}
            else:
                require(a.issue_real == APPROVAL)
                # An existing remote receipt is an independent stop condition.
                require(remote_request("status", secrets.token_hex(16)) == {"receipt": None})
                real_dir(local_path, create=True)
                result = receive(local_path, "real", secrets.token_hex(16))
        print(json.dumps(result, sort_keys=True))
    except Exception as e:
        # Never print exceptions containing command, captured output or secret.
        print("Protected transfer stopped: " + type(e).__name__, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
