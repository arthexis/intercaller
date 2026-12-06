"""Deterministic offline Intercaller bundle and verified side-by-side installer.

Linux / Debian-family system Python. No package-manager, service or network actions.
"""
import argparse
import hashlib
import fcntl
import io
import json
import os
from pathlib import Path
import re
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import zipfile

PYTHON = "/usr/bin/python3"
FILES = (
    "intercaller.py", "session_runtime.py", "mcp_stdio.py", "mcp_http.py",
    "credential_store.py", "native_bridge.h", "native_session.h", "README.md",
    "schemas/provider.schema.json", "schemas/policy.schema.json",
    "providers/demo.json", "providers/lcd-sound.json", "providers/agentops.json",
    "examples/identity.i", "examples/invalid.i", "examples/agentops-task-presets.json",
    "examples/agentops-session.json", "examples/watchtower/endpoint.json",
    "examples/watchtower/read-selection.json", "docs/design.md",
    "docs/session-resources.md", "docs/mcp-stdio.md", "docs/mcp-http.md",
    "docs/watchtower-acceptance.md", "docs/label-migration.md", "docs/install.md", "docs/toolchain.md", "docs/persistent-dispatch.md",
)
COMMANDS = {"intercaller":"intercaller.py", "intercaller-session":"session_runtime.py",
            "intercaller-mcp-lock":"mcp_stdio.py", "intercaller-credential":"credential_store.py"}
LIMIT = 2 * 1024 * 1024
MANIFEST = "bundle-manifest.json"

def require(ok, message):
    if not ok:
        raise ValueError(message)

def digest(data):
    return hashlib.sha256(data).hexdigest()

def canonical(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"))+"\n").encode("ascii")

def wrapper(module):
    return ("#!/bin/sh\nset -eu\n"
            'here=$(dirname -- "$(readlink -f -- "$0")")\n'
            'exec /usr/bin/python3 -E -s -B "$here/../'+module+'" "$@"\n').encode()

def mode(name):
    return 0o755 if name.startswith("bin/") else 0o644

def entries(source):
    out = {}
    for name in FILES:
        path = source / name
        require(path.is_file() and not path.is_symlink(), "missing/unsafe source: "+name)
        out[name] = path.read_bytes()
    out.update({"bin/"+name:wrapper(module) for name,module in COMMANDS.items()})
    require(sum(map(len,out.values())) <= LIMIT,"bundle size limit")
    return out

def manifest(out):
    return canonical({"format":1,"files":{name:digest(data) for name,data in out.items()}})

def build(source, output):
    out=entries(source)
    out[MANIFEST]=manifest(out)
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,"w",compression=zipfile.ZIP_STORED) as z:
        for name,data in sorted(out.items()):
            info=zipfile.ZipInfo(name,(1980,1,1,0,0,0))
            info.create_system=3
            info.external_attr=(stat.S_IFREG|mode(name))<<16
            z.writestr(info,data)
    raw=buf.getvalue()
    with output.open("xb") as f:
        f.write(raw)
    return {"sha256":digest(raw),"files":len(out)}

def read_bundle(path, expected):
    require(type(expected) is str and re.fullmatch("[0-9a-f]{64}",expected),"reviewed SHA-256 required")
    with path.open("rb") as f:
        raw=f.read(LIMIT+1)
    require(len(raw)<=LIMIT and digest(raw)==expected,"bundle digest/size mismatch")
    names=set(FILES)|{"bin/"+x for x in COMMANDS}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        infos=z.infolist()
        require(len(infos)==len(names)+1 and {i.filename for i in infos}==names|{MANIFEST},"unexpected bundle members")
        require(sum(i.file_size for i in infos)<=LIMIT,"expanded size limit")
        for i in infos:
            require(i.compress_type==zipfile.ZIP_STORED and stat.S_IFMT(i.external_attr>>16)==stat.S_IFREG,
                    "unsupported archive member")
        out={name:z.read(name) for name in names}
        require(z.read(MANIFEST)==manifest(out),"bundle member digest mismatch")
    for name,module in COMMANDS.items():
        require(out["bin/"+name]==wrapper(module),"invalid command wrapper")
    return dict(out, **{MANIFEST:manifest(out)})

def dependencies(ick_path=None):
    require(sys.platform=="linux" and sys.version_info >= (3,10),"Linux Python 3.10+ required")
    require(Path(sys.executable).resolve()==Path(PYTHON).resolve(),"use /usr/bin/python3")
    from jsonschema import Draft202012Validator, validators, ValidationError
    Draft202012Validator.check_schema({"type":"object"})
    require(Draft202012Validator({"type":"integer"}).is_valid(1),"jsonschema unavailable")
    a,b=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET)
    a.close();b.close()
    if ick_path is not None:
        require(Path(ick_path).is_absolute() and Path(ick_path).name=="ick" and Path(ick_path).is_file() and os.access(ick_path,os.X_OK),"explicit executable ick path required")
        ick=str(Path(ick_path).resolve())
    else:
        ick=shutil.which("ick",path="/usr/bin:/bin:/usr/local/bin")
    require(ick is not None,"C-INTERCAL compiler (ick) required")
    require(shutil.which("cc",path="/usr/bin:/bin:/usr/local/bin") is not None,"C compiler required")
    return ick

def safe_dir(path, create=False):
    if create:
        try:
            path.mkdir(mode=0o755)
        except FileExistsError:
            pass
    st=path.lstat()
    require(stat.S_ISDIR(st.st_mode) and st.st_uid==os.getuid() and not st.st_mode & 0o022,
            "installation directory must be owned by installer and not group/world writable")

def verify_release(path,out):
    safe_dir(path)
    actual=set()
    for child in path.rglob("*"):
        rel=child.relative_to(path).as_posix()
        st=child.lstat()
        if stat.S_ISDIR(st.st_mode):
            safe_dir(child)
        else:
            require(rel in out and stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid()
                    and stat.S_IMODE(st.st_mode)==mode(rel),"unsafe installed member")
            require(child.read_bytes()==out[rel],"installed release differs; refusing repair in place")
            actual.add(rel)
    require(actual==set(out),"incomplete installed release")

def smoke(release,ick):
    # No provider I/O: compile and execute only the approved mock identity.
    env={"PATH":"/usr/bin:/bin:/usr/local/bin","LANG":"C","LC_ALL":"C","PYTHONDONTWRITEBYTECODE":"1"}
    def run(argv,cwd):
        return subprocess.run(argv,cwd=cwd,env=env,check=True,stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE,timeout=30).stdout
    with tempfile.TemporaryDirectory(prefix="intercaller-smoke-") as d:
        work=Path(d)
        exe=release/"bin/intercaller"
        demo=release/"providers/demo.json"
        run([str(exe),"validate",str(demo)],work)
        grants=json.loads(run([str(exe),"fingerprints",str(demo)],work))
        (work/"policy.json").write_bytes(canonical({"version":1,"grants":grants}))
        (work/"demo.i").write_bytes((release/"examples/identity.i").read_bytes())
        run([str(exe),"generate",str(demo),"--policy","policy.json","-o","bindings.c"],work)
        run([ick,"-b","-e","demo.i","bindings.c"],work)
        require(run([str(work/"demo"),"+wimpmode"],work)==b"42\n0\n0\n","native dependency smoke failed")

def install(bundle,expected,prefix,ick_path=None):
    out=read_bundle(bundle,expected)
    ick=dependencies(ick_path) if ick_path is not None else dependencies()
    require(prefix.is_absolute() and prefix!=Path("/") and ".." not in prefix.parts,"absolute dedicated prefix required")
    # Parent directories are operator-controlled; do not follow prefix/release symlinks.
    safe_dir(prefix,create=True)
    lockfd=os.open(prefix/".install.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_CLOEXEC,0o600)
    try:
        st=os.fstat(lockfd)
        require(stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and not st.st_mode & 0o077,"unsafe install lock")
        fcntl.flock(lockfd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        return install_locked(out,expected,prefix,ick)
    finally:
        os.close(lockfd)

def install_locked(out,expected,prefix,ick):
    releases=prefix/"releases"
    safe_dir(releases,create=True)
    current=prefix/"current"
    old=None
    if current.is_symlink():
        old=os.readlink(current)
        require(re.fullmatch(r"releases/[0-9a-f]{64}",old) is not None,"unmanaged current link")
    elif current.exists():
        raise ValueError("unmanaged current path")
    release=releases/expected
    target="releases/"+expected
    if release.exists() or release.is_symlink():
        verify_release(release,out)
        if old==target:
            return {"changed":False,"sha256":expected,"previous":old}
        smoke(release,ick)
    else:
        stage=Path(tempfile.mkdtemp(prefix=".stage-",dir=releases))
        try:
            for name,data in sorted(out.items()):
                dest=stage/name
                dest.parent.mkdir(parents=True,exist_ok=True)
                dest.write_bytes(data)
                dest.chmod(mode(name))
            stage.chmod(0o755)
            smoke(stage,ick)
            verify_release(stage,out)
            # Existing releases are never overwritten; the prefix lock serializes installs.
            require(not release.exists() and not release.is_symlink(),"release appeared during install")
            stage.rename(release)
        finally:
            if stage.exists():
                shutil.rmtree(stage)
    # The link is switched only after all dependency and release checks pass.
    with tempfile.TemporaryDirectory(prefix=".link-",dir=prefix) as d:
        link=Path(d)/"current"
        link.symlink_to(target)
        os.replace(link,current)
    return {"changed":True,"sha256":expected,"previous":old}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    b=sub.add_parser("build")
    b.add_argument("--source",type=Path,required=True)
    b.add_argument("--output",type=Path,required=True)
    i=sub.add_parser("install")
    i.add_argument("--bundle",type=Path,required=True)
    i.add_argument("--sha256",required=True)
    i.add_argument("--prefix",type=Path,required=True)
    i.add_argument("--ick",type=Path)
    check=sub.add_parser("check-dependencies")
    check.add_argument("--ick",type=Path)
    a=p.parse_args()
    try:
        if a.command=="build":
            result=build(a.source,a.output)
        elif a.command=="install":
            result=install(a.bundle,a.sha256,a.prefix,a.ick)
        else:
            dependencies(a.ick)
            result={"ok":True}
        print(json.dumps(result,sort_keys=True))
    except (OSError,ValueError,ImportError,zipfile.BadZipFile,subprocess.SubprocessError) as e:
        p.exit(2,"intercaller packaging: "+str(e)+"\n")

if __name__=="__main__":
    main()
