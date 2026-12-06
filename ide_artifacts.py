"""Session-local exact-source executable cache for native synthetic jobs."""
import hashlib
import re
from pathlib import Path

MAX_ARTIFACT = 4 * 1024 * 1024

def toolchain_stamp(root):
    if root is None:
        return None
    root = Path(root)
    paths = [root / "bin/ick", root / "usr/bin/ick", Path("/usr/bin/gcc")]
    for directory in ("usr/include/ick-0.29", "usr/lib", "usr/share/ick-0.29"):
        paths.extend(p for p in (root / directory).rglob("*") if p.is_file())
    digest = hashlib.sha256()
    for path in sorted(paths):
        st = path.stat()
        digest.update(repr((str(path), str(path.resolve()), st.st_dev, st.st_ino,
                            st.st_size, st.st_mtime_ns, st.st_ctime_ns)).encode())
    return digest.digest()

def synthetic_compile_command(path, binding, root):
    """Use fixed flags with the documented rootless toolchain layout."""
    wrapper = path / "interactive-cc"
    wrapper.write_text(FAST_DRIVER.replace("@TOOLCHAIN@", str(root)), encoding="ascii")
    wrapper.chmod(0o700)
    return ["/usr/bin/env", "ICKINCLUDEDIR="+str(root / "usr/include/ick-0.29"),
            "ICKLIBDIR="+str(root / "usr/lib"), "ICKSYSDIR="+str(root / "usr/share/ick-0.29"),
            "ICKCSKELDIR="+str(root / "usr/share/ick-0.29"), "CC=./interactive-cc",
            str(root / "usr/bin/ick"), "-b", "-e", "program.i", binding]

class ArtifactCache:
    def __init__(self):
        self.clear()

    def clear(self):
        self.key = self.data = self.diagnostics = None

    def restore(self, key, target):
        if self.key != key or self.data is None:
            return None
        target.write_bytes(self.data)
        target.chmod(0o700)
        return dict(self.diagnostics, elapsed_ms=0, first_output_ms=None)

    def remember(self, key, target, diagnostics):
        if not target.is_file() or target.is_symlink():
            return
        with target.open("rb") as stream:
            data = stream.read(MAX_ARTIFACT + 1)
        if not data.startswith(b"\x7fELF") or len(data) > MAX_ARTIFACT:
            return
        self.key, self.data, self.diagnostics = key, data, dict(diagnostics)

# Match only the fixed synthetic external-link invocation. Other compiler
# command shapes retain the full GCC path.
FAST_DRIVER = r"""#!/bin/sh
set -eu
case "$*" in
"-L@TOOLCHAIN@/usr/lib -L@TOOLCHAIN@/usr/bin -L@TOOLCHAIN@/usr/bin/../lib -O2 -o program -Wl,-z,muldefs -DICK_HAVE_STDINT_H=1 -x c --std=c89 "ickectmp??????" program.cio bindings.cio -lickec")
  dispatcher=${12}
  for name in dispatch binding; do
    case "$name" in dispatch) src="$dispatcher";; binding) src=bindings.cio;; esac
    hash=$(sha256sum "$src" | cut -d ' ' -f 1)
    if [ -f "$name.key" ] && [ -f "$name.o" ] && [ "$(cat "$name.key")" = "$hash" ]; then
      printf '%s\n' "$name" >> helper-hits
    else
      /usr/bin/gcc -O0 -pipe -DICK_HAVE_STDINT_H=1 --std=c89 -x c -c "$src" -o "$name.o"
      printf '%s' "$hash" > "$name.key"
    fi
  done
  exec /usr/bin/gcc -L@TOOLCHAIN@/usr/lib -L@TOOLCHAIN@/usr/bin -L@TOOLCHAIN@/usr/bin/../lib -O0 -pipe -o program -Wl,-z,muldefs -DICK_HAVE_STDINT_H=1 --std=c89 dispatch.o -x c program.cio -x none binding.o -lickec
;;
esac
exec /usr/bin/gcc "$@" -O0 -pipe
"""

MAX_HELPER = 256 * 1024

class HelperCache:
    """Two bounded compiler-produced objects, matched by exact input hash."""
    def __init__(self):
        self.clear()

    def clear(self):
        self.items = {}

    def restore(self, path):
        for name, (key, data) in self.items.items():
            (path / (name+".key")).write_bytes(key)
            (path / (name+".o")).write_bytes(data)

    def remember(self, path):
        for name in ("dispatch", "binding"):
            keyfile, obj = path / (name+".key"), path / (name+".o")
            if any(not p.is_file() or p.is_symlink() for p in (keyfile, obj)):
                continue
            with keyfile.open("rb") as stream:
                key = stream.read(65)
            with obj.open("rb") as stream:
                data = stream.read(MAX_HELPER + 1)
            if re.fullmatch(b"[0-9a-f]{64}", key) and data.startswith(b"\x7fELF") and len(data) <= MAX_HELPER:
                self.items[name] = (key, data)

    @staticmethod
    def hits(path):
        file = path / "helper-hits"
        if not file.is_file() or file.is_symlink():
            return []
        with file.open("rb") as stream:
            values = stream.read(64).splitlines()
        return [name for name in ("dispatch", "binding") if name.encode() in values]
