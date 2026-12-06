# P5a: offline packaging and idempotent installation

This is an inert Linux/POSIX installation, initially Debian-family systems
with /usr/bin/python3 >= 3.10, python3-jsonschema (Draft 2020-12), C-INTERCAL
(ick), a working C compiler and AF_UNIX SOCK_SEQPACKET. The role validates
dependencies but never installs OS packages, downloads software, creates
users, provisions credentials, starts services, or modifies PATH. Install
dependencies separately only with operator approval. No pip/global Python
environment changes. The package is a self-contained source/runtime bundle
with four command wrappers, not a wheel or distro package. No daemon.

## Build and review

From an exact reviewed checkout on the controller:

    /usr/bin/python3 packaging/bundle.py build --source . --output /tmp/intercaller.zip

The ZIP uses a fixed allowlist, sorted names, fixed timestamps and stored
members. It includes schemas, native header, providers, examples, docs and
the runtime. It excludes working configuration, secrets, policies, tests
and caches. Output is create-only and reports SHA-256. Rebuilding identical
source bytes yields identical bytes. The digest must be approved and
transmitted independently of the artifact; it is not a signature.

    /usr/bin/python3 packaging/bundle.py check-dependencies

For an independently approved target, choose a dedicated absolute prefix
whose parent already exists, e.g. /opt/intercaller or a temporary prefix.
Prefix and release directories must be installer-owned and not writable by
other users. Ancestor directories and installer identity are trusted;
this is not a hostile same-UID sandbox.

    /usr/bin/python3 packaging/bundle.py install --bundle /tmp/intercaller.zip --sha256 REVIEWED_SHA256 --prefix /opt/intercaller

The installer checks the external digest, exact archive members and each
member digest, validates dependencies, stages a release, compiles and runs a
mock-only native smoke test, verifies files and atomically switches current.
A prefix lock serializes changes. Existing release files are never repaired
or overwritten; corruption fails closed. Identical package installation
returns changed=false. Prior releases remain available, including absolute
paths embedded in previously generated native bindings. To roll back,
reinstall the previously reviewed bundle/digest; no deletion or implicit
garbage collection. There is no automatic rollback of external effects.
The smoke test does not contact LCD-Sound, AgentOps, MCP or Watchtower.

## Ansible

After separately authorizing installation and preparing the dependencies,
use a reviewed local bundle and explicit inventory:

    ansible-playbook -i REVIEWED_INVENTORY ansible/install.yml       -e intercaller_install_enabled=true       -e intercaller_prefix=/opt/intercaller       -e intercaller_bundle=/absolute/controller/intercaller.zip       -e intercaller_bundle_sha256=REVIEWED_SHA256

The role is disabled by default. It verifies the controller checksum,
uses ephemeral staging on the target, and reports changed only when the
release pointer changes. It does not enable become or install packages.
Check mode checks inputs and controller bundle but does not predict target
changes, stage files, or run dependency checks. Use an explicit isolated
prefix for acceptance. Only a separately approved operator can select a
real inventory or privilege escalation.

## Installed commands

Under PREFIX/current/bin:

- intercaller: validate, fingerprints, generate.
- intercaller-session: launch a compiled program with private session.
- intercaller-mcp-lock: import selected MCP tools to an ungranted lockfile.
- intercaller-credential: optional operator-initiated interactive bearer
  file provisioning; never called by installation.

The wrappers resolve the actual release path, use system Python and suppress
user-site/environment Python overrides and bytecode writes. Native helpers
also suppress bytecode. No policies or credential files are installed.
Bundled Watchtower configuration uses review-required placeholders. A user
must explicitly generate and approve a policy in a private directory.

P4d live field acceptance remains pending. P5a does not authorize deployment
or claim operational acceptance. CI runs only on disposable runners using
a temporary installation prefix, mock calls and synthetic MCP fixtures.

For an explicitly approved local compiler dependency, see [toolchain.md](toolchain.md). Pass its absolute `bin/ick` wrapper via `--ick` or Ansible `intercaller_ick`; the default continues to resolve only system compiler paths. The separate compiler role never runs automatically during application installation.
