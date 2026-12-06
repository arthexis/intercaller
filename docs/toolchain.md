# P5b: local C-INTERCAL compiler

The Cortex-A72 benchmark used a temporary extraction of Debian's stock
C-INTERCAL 30:0.30-6+b2 ARM64 package on Debian 12. The toolchain installer
formalizes that approach; there is no compiler fork, system package
installation, apt-source change, sudo, or network access by the installer.

Pinned upstream binary package artifacts (not source-build reproducibility):

| Architecture | Debian version | SHA-256 |
|---|---|---|
| arm64 | 30:0.30-6+b2 | de8c7e35e96b56b175aed1b045db7582e724928dea1d126c13926c120b6f5f3a |
| amd64 | 30:0.30-6 | ca872d0503707e713a2908e4b9a75b21866f69ff7fa31891f390dd70e0033a65 |

Sources: https://packages.debian.org/trixie/arm64/intercal/download and
https://packages.debian.org/trixie/amd64/intercal/download. ARM64 package
requires libc6 >= 2.34; Bookworm has glibc 2.36. Compatibility is tested on
Bookworm, not assumed from the version alone. The compiler's documented
ICKINCLUDEDIR, ICKLIBDIR, ICKSYSDIR and ICKCSKELDIR variables relocate its
headers, archives and skeletons. Existing system GCC must be present.
License and documentation are retained from the package. No claim of
bit-for-bit reproducible upstream builds.

## Controller preparation (only when authorized)

Fetch the exact pinned package from the Debian archive with a trusted
network client, verify its published SHA-256 independently, retain the
artifact for rollback/reproducibility. The installer checks the same pin
and package metadata, extracts via dpkg-deb -x (no maintainer scripts),
records member hashes and modes, performs a real arithmetic compilation,
then atomically switches current. It refuses modified releases rather than
repair in place. Same-UID code and parent directories are trusted.

Run the separate, explicitly opt-in Ansible role with a single authorized
inventory and owner-writable prefix. Example variables (not an authorization):

    ansible-playbook -i REVIEWED_INVENTORY ansible/toolchain.yml \
      -e intercaller_toolchain_enabled=true \
      -e intercaller_toolchain_prefix=/home/example/.local/intercaller-toolchain \
      -e intercaller_toolchain_package=/absolute/controller/intercal_0.30-6+b2_arm64.deb

Check mode verifies the controller pin only, does not stage or probe the
target. The target independently validates native architecture/version/hash.
The default role refuses installation; it does not install other missing
dependencies. Subsequent invocation reports changed=0 after verifying and
smoke-testing the existing release. No shell profile or global PATH changes.

For an independently authorized Intercaller install use the explicit
compiler wrapper /home/example/.local/intercaller-toolchain/current/bin/ick
as intercaller_ick in ansible/install.yml, or --ick with packaging/bundle.py.
The bundle installer still requires system Python, JSON Schema, C compiler,
and native smoke. Benchmarks accept --ick with the same wrapper. Use the
release-specific path when pinning toolchain identity. Keep both prefixes
separate and do not delete prior releases automatically.

P5b canary remains a distinct authorization gate. P4d live Watchtower
acceptance is independent and pending. No toolchain or Intercaller
installation on example-node is performed by this source change.
