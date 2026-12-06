"""Install a checksum-pinned Debian C-INTERCAL compiler without dpkg installation."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
import tempfile

PINS={
 "aarch64":("arm64","30:0.30-6+b2","intercal_0.30-6+b2_arm64.deb","de8c7e35e96b56b175aed1b045db7582e724928dea1d126c13926c120b6f5f3a"),
 "x86_64":("amd64","30:0.30-6","intercal_0.30-6_amd64.deb","ca872d0503707e713a2908e4b9a75b21866f69ff7fa31891f390dd70e0033a65"),
}
MIRROR="https://deb.debian.org/debian/pool/main/i/intercal/"
ENV={"PATH":"/usr/bin:/bin","LANG":"C","LC_ALL":"C"}
WRAPPER="""#!/bin/sh
set -eu
root=$(dirname "$(dirname "$(readlink -f -- "$0")")")
export ICKINCLUDEDIR="$root/usr/include/ick-0.29"
export ICKLIBDIR="$root/usr/lib"
export ICKSYSDIR="$root/usr/share/ick-0.29"
export ICKCSKELDIR="$root/usr/share/ick-0.29"
export CC=/usr/bin/gcc
exec "$root/usr/bin/ick" "$@"
"""
def require(ok,msg):
    if not ok: raise ValueError(msg)

def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest() if hasattr(hashlib,"file_digest") else hashlib.sha256(f.read()).hexdigest()

def pin():
    require(platform.system()=="Linux" and platform.machine() in PINS,"unsupported toolchain architecture")
    arch,version,filename,sha=PINS[platform.machine()]
    return dict(architecture=arch,version=version,filename=filename,sha256=sha,url=MIRROR+filename)

def run(args,cwd=None):
    return subprocess.run(args,cwd=cwd,env=ENV,check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=60).stdout

def safe_dir(path,create=False):
    if create:
        try: path.mkdir(mode=0o755)
        except FileExistsError: pass
    st=path.lstat()
    require(stat.S_ISDIR(st.st_mode) and st.st_uid==os.getuid() and not st.st_mode & 0o022,"unsafe toolchain directory")

def inventory(root):
    result={}
    for p in sorted(root.rglob("*")):
        rel=p.relative_to(root).as_posix()
        if rel=="receipt.json": continue
        st=p.lstat()
        require(st.st_uid==os.getuid(),"foreign toolchain member")
        if stat.S_ISDIR(st.st_mode):
            require(not st.st_mode & 0o022,"writable toolchain directory")
        elif stat.S_ISREG(st.st_mode):
            require(not st.st_mode & 0o7022,"unsafe toolchain member mode")
            result[rel]=[stat.S_IMODE(st.st_mode),digest(p)]
        elif stat.S_ISLNK(st.st_mode):
            target=os.readlink(p)
            require(not Path(target).is_absolute() and p.resolve().is_relative_to(root.resolve()),"unsafe package link")
            result[rel]=["link",target]
        else: raise ValueError("unexpected package member")
    return result

def smoke(root):
    with tempfile.TemporaryDirectory(prefix="ick-smoke-") as d:
        work=Path(d)
        # System library arithmetic plus an external-call test is performed
        # by the installed Intercaller bundle's smoke and benchmark suite.
        (work/"smoke.i").write_text("DO .1 <- #20\nPLEASE DO .2 <- #22\nDO (1000) NEXT\nDO READ OUT .3\nDO GIVE UP\n")
        run([str(root/"bin/ick"),"-b","smoke.i"],work)
        require(run([str(work/"smoke"),"+wimpmode"],work)==b"42\n","compiler arithmetic smoke failed")

def verify(root,p):
    safe_dir(root)
    receipt=root/"receipt.json"
    st=receipt.lstat()
    require(stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and not st.st_mode & 0o022,"unsafe receipt")
    saved=json.loads(receipt.read_text())
    require(saved=={"pin":p,"files":inventory(root)},"toolchain release modified")
    require((root/"bin/ick").read_text()==WRAPPER,"unexpected compiler wrapper")
    require(digest(root/"package.deb")==p["sha256"],"installed package digest mismatch")

def install(package,prefix):
    p=pin()
    require(package.is_file() and not package.is_symlink() and package.stat().st_size<=2*1024*1024,"invalid package")
    require(digest(package)==p["sha256"],"package digest mismatch")
    require(run(["/usr/bin/dpkg-deb","-f",str(package),"Package"]).strip()==b"intercal","unexpected package")
    for field,key in (("Architecture","architecture"),("Version","version")):
        require(run(["/usr/bin/dpkg-deb","-f",str(package),field]).decode().strip()==p[key],"package metadata mismatch")
    require(prefix.is_absolute() and prefix!=Path("/") and ".." not in prefix.parts,"absolute dedicated prefix required")
    require(Path("/usr/bin/gcc").is_file(),"system GCC required")
    safe_dir(prefix,True)
    lock=os.open(prefix/".install.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_CLOEXEC,0o600)
    try:
        st=os.fstat(lock)
        require(stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and not st.st_mode & 0o077,"unsafe install lock")
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        releases=prefix/"releases";safe_dir(releases,True)
        release=releases/p["sha256"];current=prefix/"current";target="releases/"+p["sha256"]
        old=None
        if current.is_symlink():
            old=os.readlink(current)
            require(re.fullmatch("releases/[0-9a-f]{64}",old),"unmanaged current link")
        elif current.exists(): raise ValueError("unmanaged current")
        if release.exists() or release.is_symlink():
            verify(release,p)
            smoke(release)
            if old==target: return {"changed":False,"ick":str(release/"bin/ick"),"pin":p}
        else:
            stage=Path(tempfile.mkdtemp(prefix=".stage-",dir=releases))
            try:
                # Copy verified bytes before extraction, then verify the copy.
                shutil.copyfile(package,stage/"package.deb")
                require(digest(stage/"package.deb")==p["sha256"],"staged package mismatch")
                run(["/usr/bin/dpkg-deb","-x",str(stage/"package.deb"),str(stage)])
                (stage/"bin").mkdir()
                (stage/"bin/ick").write_text(WRAPPER)
                (stage/"bin/ick").chmod(0o755)
                stage.chmod(0o755)
                (stage/"receipt.json").write_text(json.dumps({"pin":p,"files":inventory(stage)},sort_keys=True)+"\n")
                verify(stage,p);smoke(stage)
                stage.rename(release)
            finally:
                if stage.exists(): shutil.rmtree(stage)
        with tempfile.TemporaryDirectory(prefix=".link-",dir=prefix) as d:
            link=Path(d)/"current";link.symlink_to(target);os.replace(link,current)
        return {"changed":True,"ick":str(release/"bin/ick"),"pin":p}
    finally: os.close(lock)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="cmd",required=True)
    sub.add_parser("pin")
    i=sub.add_parser("install");i.add_argument("--package",type=Path,required=True);i.add_argument("--prefix",type=Path,required=True)
    args=parser.parse_args()
    try:
        result=pin() if args.cmd=="pin" else install(args.package.absolute(),args.prefix)
        print(json.dumps(result,sort_keys=True))
    except (OSError,ValueError,subprocess.SubprocessError) as e:
        parser.exit(2,"toolchain: "+str(e)+"\n")
if __name__=="__main__":main()
