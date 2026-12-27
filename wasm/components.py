"""Reviewed distribution boundaries. License expressions describe upstream terms."""
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Component:
    name: str
    version: str
    license: str
    source: str
    attribution: str
    notices: tuple
    requires: tuple = ()


LLVM = "Apache-2.0 WITH LLVM-exception"
GPL = "GPL-2.0-or-later"
WASI_LLVM = "ab4b5a2db582958af1ee308a790cfdb42bd24720"
LIBC = "574b88da481569b65a237cb80daf9a2d5aeaf82d"
REBUILD = "01e2c4be8ea25c809281738f1f45aa5ae5503ef0"


def catalog(revision, pins):
    compiler = Path(__file__).with_name("compiler-revision").read_text().strip()
    fork = "https://github.com/arthexis/c-intercal/tree/" + compiler
    llvm = "https://github.com/llvm/llvm-project/tree/"
    libc = "https://github.com/WebAssembly/wasi-libc/tree/" + LIBC
    return {
        "intercaller": Component("Intercaller", revision, GPL,
            "https://github.com/arthexis/intercaller/tree/" + revision,
            "Intercaller contributors. Applies to independently authored project code where authorized.",
            ("INTERCALLER.md", "c-intercal-COPYING.txt", "PROVENANCE.md"),
            ("emitter", "runtime", "browsercc", "shim")),
        "emitter": Component("C-INTERCAL emitter", compiler, GPL, fork,
            "Copyright © 1996 Eric S. Raymond, © 2006–2008 Alex Smith and contributors. Arthexis fork of 0.30. "
            "Wasm ABI adaptations and diagnostic path remapping are recorded in the build recipes.",
            ("c-intercal-COPYING.txt",), ("skeleton", "bison", "emscripten")),
        "bison": Component("GNU Bison parser skeleton", "2.4.1",
            "GPL-3.0-or-later WITH Bison-exception-2.2",
            "https://deb.debian.org/debian/pool/main/i/intercal/intercal_0.30.orig.tar.gz",
            "Free Software Foundation, Inc. Embedded in prebuilt/parser.c. "
            "The upstream exception applies to the parser skeleton.", ("bison-parser.txt",)),
        "skeleton": Component("C-INTERCAL ick-wrap.c", compiler, "LicenseRef-ICK-Wrap",
            fork + "/src/ick-wrap.c", "The upstream skeleton permits unrestricted reuse. "
            "This exception does not extend to the linked runtime.", ("ick-wrap.txt",)),
        "runtime": Component("C-INTERCAL libick and headers", compiler, GPL, fork,
            "Copyright © 1996 Eric S. Raymond, © 2006–2008 Alex Smith and contributors. The program linker uses libick.a. "
            "Review redistribution of linked programs separately.", ("c-intercal-COPYING.txt",)),
        "browsercc": Component("@arthexis/browsercc", "0.1.1-arthexis.1", "MIT",
            "https://github.com/arthexis/intercaller/tree/" + REBUILD,
            "Arthexis rebuild. MIT applies to the BrowserCC driver. Bundled tools retain their own terms.",
            ("browsercc/ARTHEXIS-NOTICES.md", "browsercc/PROVENANCE.json"),
            ("driver", "clang", "lld", "sysroot")),
        "driver": Component("BrowserCC", "0.1.1", "MIT",
            "https://github.com/BertalanD/browsercc/tree/" + pins["browsercc_source"],
            "Daniel Bertalan. The driver is unmodified. Intercaller selects C mode via a worker flag.",
            ("browsercc/LICENSE",)),
        "clang": Component("LLVM Clang", "20.1.2", LLVM, llvm + pins["llvm_source"],
            "LLVM Project contributors. Rebuilt for WebAssembly.",
            ("browsercc/llvm20-clang.txt", "browsercc/llvm20-root.txt",
             "browsercc/llvm-rebuilt.txt", "llvm-support.txt"),
            ("emscripten",)),
        "lld": Component("LLVM LLD", "20.1.2", LLVM, llvm + pins["llvm_source"],
            "LLVM Project contributors. Rebuilt for WebAssembly.",
            ("browsercc/llvm20-lld.txt", "browsercc/llvm20-root.txt", "llvm-support.txt"), ("emscripten",)),
        "emscripten": Component("Emscripten runtime", pins["emscripten"], "MIT OR NCSA",
            "https://github.com/emscripten-core/emscripten/tree/" + pins["emscripten"],
            "Emscripten authors. Includes Node.js portions with their own attribution.",
            ("browsercc/emscripten.txt", "browsercc/emscripten-rebuilt.txt",
             "browsercc/emscripten-authors.txt"), ("musl", "dlmalloc")),
        "shim": Component("@bjorn3/browser_wasi_shim", "0.4.2", "MIT OR Apache-2.0",
            "https://github.com/bjorn3/browser_wasi_shim/tree/v0.4.2",
            "bjorn3 and contributors. Browser WASI adapter.",
            ("wasi-MIT.txt", "wasi-APACHE.txt")),
        "sysroot": Component("BrowserCC reduced WASI SDK sysroot", pins["wasi_sdk"], "",
            "https://github.com/WebAssembly/wasi-sdk/releases/tag/wasi-sdk-25",
            "WebAssembly contributors. Reduced SDK with Clang headers, builtins and BrowserCC header shim. "
            "Component-specific licenses apply.", ("browsercc/PROVENANCE.json",),
            ("wasi-libc", "wasi-llvm", "clang", "driver")),
        "wasi-llvm": Component("WASI SDK LLVM libraries", WASI_LLVM, LLVM, llvm + WASI_LLVM,
            "LLVM Project contributors. compiler-rt, libc++, libc++abi.",
            ("browsercc/wasi25-llvm.txt", "browsercc/wasi25-compiler-rt.txt",
             "browsercc/wasi25-libcxx.txt", "browsercc/wasi25-libcxxabi.txt")),
        "wasi-libc": Component("wasi-libc", LIBC, "", libc,
            "WebAssembly contributors. Apache-2.0 with LLVM exceptions, Apache-2.0, MIT and "
            "component-specific terms. The source tree includes both allocator notices.",
            ("browsercc/wasi-LICENSE", "browsercc/wasi-libc-apache.txt",
             "browsercc/wasi-libc-apache-plain.txt", "browsercc/wasi-libc-mit.txt",
             "browsercc/wasi-tools_wasi-headers_LICENSE", "browsercc/emmalloc-notice.txt"),
            ("musl", "fts", "cloudlibc", "dlmalloc")),
        "musl": Component("musl", "", "MIT", "https://musl.libc.org/",
            "Rich Felker and contributors. See the copyright file for exceptions and individual credits.",
            ("browsercc/wasi-libc-musl.txt",), ("tre",)),
        "tre": Component("TRE regular expressions in musl", "", "BSD-2-Clause",
            libc + "/libc-top-half/musl/src/regex",
            "Ville Laurikari. Modified by Rich Felker.", ("musl-tre.txt",)),
        "fts": Component("musl-fts", "1.2.7", "BSD-3-Clause", libc + "/fts/musl-fts",
            "Regents of the University of California. Includes wasi-libc modifications.",
            ("browsercc/wasi-fts-copying.txt", "browsercc/wasi-fts_musl-fts_NOTICE.wasi-libc.md")),
        "cloudlibc": Component("CloudABI libc", "", "BSD-2-Clause", libc + "/libc-bottom-half/cloudlibc",
            "Nuxi and contributors.", ("browsercc/wasi-libc-cloudlibc.txt",)),
        "dlmalloc": Component("dlmalloc", "2.8.6", "CC0-1.0", "https://gee.cs.oswego.edu/dl/html/malloc.html",
            "Doug Lea. See the bundled allocator notice.", ("browsercc/dlmalloc-notice.txt",)),
    }


def assets():
    files = {
        "intercaller": ["index.html", "ide.js", "worker.mjs"],
        "emitter": ["ick.wasm", "ick.mjs"],
        "runtime": ["runtime/" + n for n in
                    "libick.a abcess.h fiddle.h ick_bool.h ick_ec.h ick_lose.h yuk.h".split()],
        "shim": ["vendor/wasi/" + n + ".js" for n in
                 "debug fd fs_mem fs_opfs index strace wasi_defs wasi".split()],
        "driver": ["vendor/browsercc/index.js"],
        "sysroot": ["vendor/browsercc/sysroot.tar"],
        "clang": ["vendor/browsercc/clang.js", "vendor/browsercc/clang.wasm"],
        "lld": ["vendor/browsercc/lld.js", "vendor/browsercc/lld.wasm"],
    }
    return {path: ref for ref, paths in files.items() for path in paths}
