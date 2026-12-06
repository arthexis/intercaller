"""Isolated Ansible convergence and installed native MCP smoke; no managed nodes."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT=Path(__file__).resolve().parents[1]
def run(argv,cwd=ROOT,expected=0,env=None):
    proc=subprocess.run([str(x) for x in argv],cwd=cwd,env=env,stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,text=True,timeout=120)
    if expected==0:
        assert proc.returncode==0,proc.stdout+proc.stderr
    else:
        assert proc.returncode!=0,proc.stdout+proc.stderr
    return proc.stdout

def build(source,dest):
    return json.loads(run(["/usr/bin/python3",ROOT/"packaging/bundle.py","build","--source",source,"--output",dest]))["sha256"]

with tempfile.TemporaryDirectory(prefix="intercaller-install-test-") as d:
    base=Path(d);prefix=base/"prefix";archive=base/"bundle.zip"
    sha=build(ROOT,archive)
    env=dict(os.environ,ANSIBLE_NOCOLOR="1",ANSIBLE_STDOUT_CALLBACK="default",
             ANSIBLE_LOCAL_TEMP=str(base/"ansible-local"),ANSIBLE_REMOTE_TEMP=str(base/"ansible-remote"))
    variables={"intercaller_install_enabled":True,"intercaller_prefix":str(prefix),
               "intercaller_bundle":str(archive),"intercaller_bundle_sha256":sha,
               "ansible_python_interpreter":"/usr/bin/python3"}
    ick=os.environ.get("INTERCALLER_TEST_ICK","ick")
    if ick!="ick": variables["intercaller_ick"]=ick
    def play(extra=None,check=False,fail=False):
        args=["ansible-playbook","-i","localhost,","-c","local",ROOT/"ansible/install.yml",
              "-e",json.dumps(dict(variables,**(extra or {})))]
        if check:args.append("--check")
        result=run(args,expected=1 if fail else 0,env=env)
        if not fail:
            print(result.split("PLAY RECAP")[-1].strip())
        return result
    play({"intercaller_install_enabled":False},fail=True)
    assert not prefix.exists()
    play(check=True)
    assert not prefix.exists()
    assert re.search(r"changed=1\b",play())
    assert re.search(r"changed=0\b",play())
    release=prefix/"releases"/sha
    assert (prefix/"current").resolve()==release
    assert not (prefix/"current/policy.json").exists()
    assert not (prefix/"current/credentials").exists()
    for exe in ("intercaller","intercaller-session","intercaller-mcp-lock","intercaller-credential"):
        assert (prefix/"current/bin"/exe).is_file()
        run([prefix/"current/bin"/exe,"--help"],cwd=base)
    # Use installed wrappers exclusively; external synthetic server fixture only.
    endpoint={"argv":["/usr/bin/python3",str(ROOT/"tests/fixtures/mcp_server.py"),str(base)],
              "timeout_ms":3000}
    (base/"endpoint.json").write_text(json.dumps(endpoint))
    (base/"select.json").write_text(json.dumps({"alpha":{"permission":"read","presets":{"1":{"value":41}}}}))
    bin=prefix/"current/bin"
    run([bin/"intercaller-mcp-lock","--endpoint","endpoint.json","--select","select.json","--output","lock.json"],cwd=base)
    lock=json.loads((base/"lock.json").read_text())
    import hashlib
    endpoint_sha=hashlib.sha256(json.dumps(endpoint,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode("ascii")).hexdigest()
    lock["functions"].append({"name":"project","label":16080,"argument":{"register":":1","min":1,"max":4294967295},
        "result":":8","permission":"read","transport":{"type":"mcp-resource","operation":"uint32",
        "endpoint_sha256":endpoint_sha,"pointer":"/structuredContent/value"}})
    (base/"lock.json").write_text(json.dumps(lock))
    grants=json.loads(run([bin/"intercaller","fingerprints","lock.json"],cwd=base))
    (base/"policy.json").write_text(json.dumps({"version":1,"grants":grants}))
    (base/"demo.i").write_text("""DO :1 <- #1
DO :8 <- #0
PLEASE DO .9 <- #99
DO .10 <- #99
DO (16000) NEXT
DO :1 <- :8
PLEASE DO (16080) NEXT
DO READ OUT :8 + .9
DO GIVE UP
""")
    run([bin/"intercaller","generate","lock.json","--policy","policy.json","-o","bindings.c"],cwd=base)
    run([ick,"-b","-e","demo.i","bindings.c"],cwd=base)
    output=run([bin/"intercaller-session","--manifest","lock.json","--policy","policy.json","--","./demo","+wimpmode"],cwd=base)
    assert output=="42\n0\n",repr(output)
    run([bin/"intercaller","generate","lock.json","--policy","policy.json","--persistent","-o","direct-bindings.c"],cwd=base)
    (base/"direct.i").write_bytes((base/"demo.i").read_bytes())
    run([ick,"-b","-e","direct.i","direct-bindings.c"],cwd=base)
    output=run([bin/"intercaller-session","--persistent","--manifest","lock.json","--policy","policy.json","--","./direct","+wimpmode"],cwd=base)
    assert output=="42\n0\n",repr(output)
    assert re.search(r"changed=0\b",play()),"installed runtime modified release"
    # Build a second reviewed package with only documentation differing.
    src=base/"source";shutil.copytree(ROOT,src,ignore=shutil.ignore_patterns(".git","__pycache__"))
    with (src/"README.md").open("a") as f:f.write("\nSynthetic second release.\n")
    second=base/"second.zip";second_sha=build(src,second)
    assert second_sha!=sha
    assert re.search(r"changed=1\b",play({"intercaller_bundle":str(second),"intercaller_bundle_sha256":second_sha}))
    assert (prefix/"current").resolve()==prefix/"releases"/second_sha
    assert release.is_dir()
    # Old native binding remains valid using original absolute release paths.
    output=run([bin/"intercaller-session","--manifest","lock.json","--policy","policy.json","--","./demo","+wimpmode"],cwd=base)
    assert output=="42\n0\n",repr(output)
    assert re.search(r"changed=1\b",play())
    assert (prefix/"current").resolve()==release
    assert re.search(r"changed=0\b",play())
    print("Isolated install, convergence, installed MCP and rollback passed")
