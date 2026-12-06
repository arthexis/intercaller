"""Streamable HTTP transport for explicitly reviewed MCP endpoints."""
import collections
import contextlib
import http.client
import os
from pathlib import Path
import re
import signal
import ssl
import stat
import time
from urllib.parse import urlsplit

import intercaller as ic

MODERN = "2026-07-28"
LEGACY = "2025-11-25"
MAX_LINE = 65536
MAX_BODY = 262144
MAX_BYTES = 524288

def check(ok, message):
    if not ok:
        raise ValueError(message)

def validate_http(endpoint):
    ic.exact(endpoint, ("url","timeout_ms","protocol","credential_file"))
    url = endpoint["url"]
    check(type(url) is str and 0 < len(url) <= 2048 and url.isascii()
          and all(33 <= ord(c) <= 126 for c in url), "invalid endpoint URL")
    p = urlsplit(url)
    check(p.scheme in ("http","https") and bool(p.hostname) and not p.username
          and p.password is None and not p.fragment and not p.query
          and "@" not in p.netloc and p.path.startswith("/"), "invalid HTTP endpoint")
    check(p.scheme == "https" or p.hostname in ("127.0.0.1","::1"), "HTTPS required outside loopback")
    check(p.port is None or 1 <= p.port <= 65535, "invalid port")
    check(endpoint["protocol"] in (LEGACY,"2025-03-26",MODERN),"unsupported explicit HTTP protocol")
    check(type(endpoint["timeout_ms"]) is int and 1 <= endpoint["timeout_ms"] <= 5000,"invalid deadline")
    ref=endpoint["credential_file"]
    check(ref is None or (type(ref) is str and len(ref) <= 512 and ref.startswith("/")
          and str(Path(ref)) == ref and ".." not in Path(ref).parts
          and all(32 <= ord(c) <= 126 for c in ref)), "invalid credential reference")

def credential(ref):
    if ref is None:
        return None
    # Never follow the final symlink, or block opening a FIFO. Owner-only regular file.
    fd=os.open(ref,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC)
    try:
        st=os.fstat(fd)
        check(stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid()
              and st.st_mode & 0o077 == 0 and st.st_size <= 4096,"unsafe credential file")
        raw=os.read(fd,4097)
        check(len(raw)<=4096,"credential too large")
        token=raw.decode("ascii").rstrip("\r\n")
        check(bool(re.fullmatch(r"[A-Za-z0-9._~+/-]+=*",token)), "invalid bearer token")
        return token
    finally:
        os.close(fd)

@contextlib.contextmanager
def alarm(seconds):
    # The launcher is serial and runs on the main thread. Bound DNS, headers and
    # slow-drip bodies with a wall-clock alarm as well as socket timeouts.
    check(seconds > 0,"deadline expired")
    check(signal.getitimer(signal.ITIMER_REAL)==(0.0,0.0),"nested deadline not supported")
    old=signal.getsignal(signal.SIGALRM)
    def expired(*_):
        raise TimeoutError("MCP HTTP deadline")
    signal.signal(signal.SIGALRM,expired)
    signal.setitimer(signal.ITIMER_REAL,seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL,0)
        signal.signal(signal.SIGALRM,old)

class Http:
    """Transport interface: send/receive, version selection, lifecycle close."""
    def __init__(self,endpoint):
        validate_http(endpoint)
        self.endpoint=endpoint
        self.url=urlsplit(endpoint["url"])
        self.version=endpoint["protocol"]
        self.modern=self.version==MODERN
        self.session_id=None
        self.queue=collections.deque()
        self.total=0
        self.deadline=0
        self.token=None
        self.closed=False

    def reset(self):
        check(not self.closed and not self.queue,"invalid HTTP session state")
        self.deadline=time.monotonic()+self.endpoint["timeout_ms"]/1000
        self.total=0

    def __enter__(self):
        self.token=credential(self.endpoint["credential_file"])
        self.reset()
        return self

    def set_version(self, version):
        check(not self.modern and version in ("2025-11-25","2025-06-18","2025-03-26"),
              "incompatible Streamable HTTP version")
        self.version=version

    def __exit__(self,*args):
        self.close()

    def close(self):
        if self.closed:
            return
        try:
            if self.session_id is not None and not self.modern:
                self.deadline=time.monotonic()+0.5
                self.exchange("DELETE",None)
        except (OSError,ValueError,http.client.HTTPException):
            pass
        finally:
            self.closed=True
            self.session_id=None
            self.token=None
            self.queue.clear()

    def remaining(self):
        remaining=self.deadline-time.monotonic()
        if remaining<=0:
            raise TimeoutError("MCP HTTP deadline")
        return remaining

    def read(self,response, line=False):
        self.remaining()
        limit=min(MAX_LINE+1 if line else MAX_BODY+1, MAX_BYTES-self.total+1)
        check(limit>0,"HTTP output cap")
        data=response.readline(limit) if line else response.read(limit)
        self.total+=len(data)
        check(self.total<=MAX_BYTES and (not line or len(data)<=MAX_LINE),"HTTP output cap")
        return data

    def events(self,response,rid):
        data=[]
        size=0
        while True:
            line=self.read(response,line=True)
            check(bool(line),"SSE ended before final response")
            line=line.rstrip(b"\r\n")
            if not line:
                if not data:
                    continue
                raw=b"\n".join(data)
                data=[]
                size=0
                if not raw:
                    continue
                msg=ic.parse(raw)
                check(type(msg) is dict,"invalid SSE message")
                check(not ("method" in msg and "id" in msg),"reverse requests unsupported")
                self.queue.append(msg)
                check(len(self.queue)<=128,"SSE message cap")
                if "id" in msg and "method" not in msg:
                    check(type(msg["id"]) is type(rid) and msg["id"]==rid,"wrong SSE response ID")
                    return
            elif line.startswith(b"data:"):
                value=line[5:]
                if value.startswith(b" "):
                    value=value[1:]
                size+=len(value)+1
                check(size<=MAX_LINE,"SSE event cap")
                data.append(value)
            # Comments, event/id/retry fields are ignored. No reconnect/replay.

    def exchange(self,method,obj):
        headers={"Accept":"application/json, text/event-stream"}
        if self.token is not None:
            headers["Authorization"]="Bearer "+self.token
        if self.modern or (obj or {}).get("method")!="initialize":
            headers["MCP-Protocol-Version"]=self.version
        if self.session_id is not None:
            headers["Mcp-Session-Id"]=self.session_id
        body=None
        if obj is not None:
            headers["Content-Type"]="application/json"
            if self.modern:
                headers["Mcp-Method"]=obj["method"]
                if obj["method"]=="tools/call":
                    name=obj["params"]["name"]
                    check(type(name) is str and name.isascii() and all(33<=ord(c)<=126 for c in name),
                          "invalid tool routing name")
                    headers["Mcp-Name"]=name
            body=ic.canonical(obj).encode("ascii")
            check(len(body)<=MAX_LINE,"HTTP request cap")
        with alarm(self.remaining()):
            if self.url.scheme=="https":
                conn=http.client.HTTPSConnection(self.url.hostname,self.url.port,
                    timeout=self.remaining(),context=ssl.create_default_context())
            else:
                conn=http.client.HTTPConnection(self.url.hostname,self.url.port,timeout=self.remaining())
            try:
                conn.request(method,self.url.path,body=body,headers=headers)
                response=conn.getresponse()
                if method=="DELETE":
                    check(response.status in (200,202,204,404,405),"session close rejected")
                    return
                if response.status in (401,403):
                    from mcp_stdio import AuthorizationError
                    raise AuthorizationError("HTTP authorization denied")
                check(response.status in (200,202),"HTTP request rejected")
                sid=response.getheader("Mcp-Session-Id")
                if sid is not None:
                    check(not self.modern and bool(re.fullmatch(r"[\x21-\x7e]{1,256}",sid)),
                          "invalid session header")
                    check((obj.get("method")=="initialize" and self.session_id is None)
                          or sid==self.session_id,"unexpected session ID")
                    self.session_id=sid
                if "id" not in obj:
                    check(response.status==202 and not self.read(response),"notification rejected")
                    return
                check(response.status==200,"missing HTTP response")
                media=response.getheader("Content-Type","").split(";",1)[0].strip().lower()
                if media=="application/json":
                    raw=self.read(response)
                    check(len(raw)<=MAX_BODY,"HTTP body cap")
                    self.queue.append(ic.parse(raw))
                elif media=="text/event-stream":
                    self.events(response,obj["id"])
                else:
                    raise ValueError("unsupported HTTP content type")
            finally:
                conn.close()

    def send(self,obj):
        check(not self.queue,"unconsumed HTTP response")
        self.exchange("POST",obj)

    def receive(self):
        check(bool(self.queue),"missing HTTP response")
        return self.queue.popleft()
