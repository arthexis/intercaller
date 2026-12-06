"""Run only on disposable Debian 12 CI workers, never on a managed node."""
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import urllib.request

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("toolchain",ROOT/"packaging/toolchain.py")
tc=importlib.util.module_from_spec(spec);spec.loader.exec_module(tc)
assert os.getuid()!=0,"test must be unprivileged"
assert shutil.which("ick") is None,"test requires no system ick"
assert "VERSION_ID=\"12\"" in Path("/etc/os-release").read_text()
def run(args,env=None,fail=False):
    p=subprocess.run([str(x) for x in args],env=env,cwd=ROOT,text=True,
                     stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=180)
    assert (p.returncode!=0 if fail else p.returncode==0),p.stdout+p.stderr
    return p.stdout

with tempfile.TemporaryDirectory(prefix="local-toolchain-test-") as d:
    base=Path(d);p=tc.pin();package=base/p["filename"]
    with urllib.request.urlopen(p["url"],timeout=30) as response:
        raw=response.read(2*1024*1024+1)
    assert len(raw)<=2*1024*1024
    package.write_bytes(raw)
    assert tc.digest(package)==p["sha256"]
    prefix=base/"compiler"
    env=dict(os.environ,ANSIBLE_NOCOLOR="1",ANSIBLE_STDOUT_CALLBACK="default",
             ANSIBLE_LOCAL_TEMP=str(base/"ansible-local"),ANSIBLE_REMOTE_TEMP=str(base/"ansible-remote"))
    vars={"intercaller_toolchain_enabled":True,"intercaller_toolchain_prefix":str(prefix),
          "intercaller_toolchain_package":str(package),"ansible_python_interpreter":"/usr/bin/python3"}
    def play(extra=None,check=False,fail=False):
        argv=["ansible-playbook","-i","localhost,","-c","local",ROOT/"ansible/toolchain.yml",
              "-e",json.dumps(dict(vars,**(extra or {})))]
        if check:argv.append("--check")
        out=run(argv,env,fail)
        if not fail:print(out.split("PLAY RECAP")[-1].strip(),flush=True)
        return out
    play({"intercaller_toolchain_enabled":False},fail=True)
    assert not prefix.exists()
    play(check=True)
    assert not prefix.exists()
    bad=base/"bad.deb";bad.write_bytes(raw+b"x")
    play({"intercaller_toolchain_package":str(bad)},fail=True)
    assert not prefix.exists()
    assert re.search(r"changed=1\b",play())
    assert re.search(r"changed=0\b",play())
    release=prefix/"releases"/p["sha256"]
    assert (prefix/"current").resolve()==release
    tc.verify(release,p)
    assert shutil.which("ick") is None
    assert run(["dpkg-query","-W","-f=${db:Status-Status}","intercal"],fail=True)==""
    print("Pinned compiler",p["architecture"],p["version"],p["sha256"],flush=True)
    # The established isolated packaging suite now compiles both legacy and
    # persistent native MCP calls with this compiler, plus rollback.
    output=run(["/usr/bin/python3","-B",ROOT/"tests/install_isolated.py"],
               dict(env,INTERCALLER_TEST_ICK=str(release/"bin/ick")))
    print(output,flush=True)
    tc.verify(release,p)
    (release/"bin/ick").write_text("tampered")
    play(fail=True)
    assert (prefix/"current").resolve()==release
    print("Debian 12 nonroot toolchain and installed native tests passed",flush=True)
