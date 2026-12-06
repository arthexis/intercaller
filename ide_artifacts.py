"""Session-local exact-source executable cache for isolated synthetic jobs."""
import hashlib
from pathlib import Path

MAX_ARTIFACT = 4 * 1024 * 1024

def toolchain_stamp(mounts):
    if not mounts:
        return None
    root = Path(mounts[1])
    paths = [root / "bin/ick", root / "usr/bin/ick", Path("/usr/bin/gcc")]
    for directory in ("usr/include/ick-0.29", "usr/lib", "usr/share/ick-0.29"):
        paths.extend(p for p in (root / directory).rglob("*") if p.is_file())
    digest = hashlib.sha256()
    for path in sorted(paths):
        st = path.stat()
        digest.update(repr((str(path), str(path.resolve()), st.st_dev, st.st_ino,
                            st.st_size, st.st_mtime_ns, st.st_ctime_ns)).encode())
    return digest.digest()

def synthetic_compile_command(path, binding):
    """Use fixed flags with the documented rootless toolchain layout."""
    wrapper = path / "interactive-cc"
    wrapper.write_text('#!/bin/sh\nexec /usr/bin/gcc "$@" -O0 -pipe\n', encoding="ascii")
    wrapper.chmod(0o700)
    return ["/usr/bin/env", "ICKINCLUDEDIR=/toolchain/usr/include/ick-0.29",
            "ICKLIBDIR=/toolchain/usr/lib", "ICKSYSDIR=/toolchain/usr/share/ick-0.29",
            "ICKCSKELDIR=/toolchain/usr/share/ick-0.29", "CC=/work/interactive-cc",
            "/toolchain/usr/bin/ick", "-b", "-e", "program.i", binding]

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
