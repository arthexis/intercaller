# Experimental distribution notices (review pending)

The browser compiler is the private @arthexis/browsercc 0.1.1-arthexis.1
rebuild from [run 51070656394](https://github.com/arthexis/intercaller/actions/runs/51070656394)
at Intercaller 01e2c4be8ea25c809281738f1f45aa5ae5503ef0.
The package SHA-256 is
`d4ab79700b4e767e894f0f166a4c9e0c7a4a3312bbb7737d1dfeaf473b3a475f`.
Its [manifest](browsercc/PROVENANCE.json) lists all seven dist hashes and
pinned inputs. The site uses six of them unchanged, omitting index.d.ts.
The worker selects the C driver explicitly. BrowserCC 0.1.1 from npm used
an unpinned SDK and is not an accepted input. Repeating a build with the
same package tests integration, not the reproducibility of LLVM itself.

- [BrowserCC source](https://github.com/BertalanD/browsercc/tree/86168bacf0fe7c662e3e65a2e3006ceb159cd0dc), MIT. See browsercc/LICENSE and browsercc/ARTHEXIS-NOTICES.md.
- [LLVM 20.1.2](https://github.com/llvm/llvm-project/tree/58df0ef89dd64126512e4ee27b4ac3fd8ddf6247), Emscripten 4.0.23, WASI SDK 25 sysroot and builtins. See browsercc/ for rebuilt package notices.
- [WASI SDK 25 LLVM](https://github.com/llvm/llvm-project/tree/ab4b5a2db582958af1ee308a790cfdb42bd24720) and [wasi-libc](https://github.com/WebAssembly/wasi-libc/tree/574b88da481569b65a237cb80daf9a2d5aeaf82d).
- Browser WASI shim 0.4.2, MIT OR Apache-2.0. This separate npm input is verified by SHA-512 before extracting its modules and licenses.
- [C-INTERCAL emitter and runtime](https://github.com/arthexis/c-intercal/tree/7b133f0c1918ff55163b91d327ccfc0d2398e60d), built with the pinned Emscripten SDK for the emitter and Clang 18 for the runtime. Retain upstream GPL notices. The skeleton exception does not extend to libick.a.

Intercaller-authored code is GPL-2.0-or-later where authorized. See the
repository LICENSING.md. Third-party terms remain unchanged. The rehearsal
retains the BrowserCC source snapshot and build recipe separately from
the site. Before distribution, review all notices and provide the matching
complete corresponding source, modifications and build scripts. A repository
link alone is insufficient. This audit draft grants no release authorization.
