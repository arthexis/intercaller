"""Exact staged bytes and estimated gzip transfer size, without publication."""
import gzip
import json
from pathlib import Path
import sys

root=Path(sys.argv[1])
files={}
for path in sorted(root.rglob("*")):
    if path.is_file():
        raw=path.read_bytes()
        files[str(path.relative_to(root))]=dict(raw_bytes=len(raw),gzip_bytes=len(gzip.compress(raw,compresslevel=6,mtime=0)))
print(json.dumps(dict(raw_bytes=sum(x["raw_bytes"] for x in files.values()),
                      gzip_bytes=sum(x["gzip_bytes"] for x in files.values()),
                      files=files)))
