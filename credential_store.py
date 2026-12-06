"""Provision or rotate an owner-private bearer file without echo or argv secrets."""
import argparse
import getpass
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import warnings

def store(path,token,replace=False):
    path=Path(path)
    if not path.is_absolute() or ".." in path.parts or not path.name:
        raise ValueError("absolute credential path required")
    if type(token) is not str or len(token)>4095 or not re.fullmatch(r"[A-Za-z0-9._~+/-]+=*",token):
        raise ValueError("invalid bearer token")
    dfd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC)
    tmp=".intercaller-"+secrets.token_hex(16)
    created=False
    try:
        st=os.fstat(dfd)
        if st.st_uid!=os.getuid() or st.st_mode & 0o077:
            raise ValueError("credential directory must be owner-private")
        if replace:
            old=os.stat(path.name,dir_fd=dfd,follow_symlinks=False)
            if not stat.S_ISREG(old.st_mode) or old.st_uid!=os.getuid() or old.st_mode & 0o077:
                raise ValueError("unsafe credential destination")
        fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=dfd)
        created=True
        with os.fdopen(fd,"wb") as stream:
            stream.write(token.encode("ascii")+b"\n")
            stream.flush()
            os.fsync(stream.fileno())
        if replace:
            os.replace(tmp,path.name,src_dir_fd=dfd,dst_dir_fd=dfd)
            created=False
        else:
            os.link(tmp,path.name,src_dir_fd=dfd,dst_dir_fd=dfd,follow_symlinks=False)
        os.fsync(dfd)
    finally:
        if created:
            os.unlink(tmp,dir_fd=dfd)
        os.close(dfd)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("path",type=Path)
    p.add_argument("--replace",action="store_true")
    a=p.parse_args()
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        p.exit(2,"protected interactive terminal required\n")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error",getpass.GetPassWarning)
            token=getpass.getpass("Bearer (hidden): ")
        store(a.path,token,a.replace)
    except (OSError,ValueError,EOFError,getpass.GetPassWarning):
        p.exit(2,"Credential provisioning failed; verify private directory and destination.\n")
    print("Credential file provisioned; no token displayed.")

if __name__=="__main__":main()
