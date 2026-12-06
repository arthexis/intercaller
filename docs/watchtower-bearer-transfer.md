# P4d protected one-shot bearer transfer

This is an operator-only utility, not an MCP tool, daemon, installed application
component, OAuth client or new authorization mechanism. It assumes the already
authorized example-node (operator-approved account and UID) SSH alias watchtower, pinned host key,
noninteractive operator sudo, trusted operating systems and an approved exact
checkout of this repository. It must not be invoked by untrusted agents,
ordinary MCP requests or automation. Never run with shell tracing, debugger,
process recording or a compromised host.

## Synthetic validation (no real issuer)

On the authorized node from a reviewed exact checkout (example identifiers below are illustrative; real operations require a separately provisioned administrator-owned policy):

    /usr/bin/python3 -B -m unittest discover -s tests -p test_watchtower_bearer_transfer.py -v
    /usr/bin/python3 -B watchtower_bearer_transfer.py --synthetic-ssh

The SSH test uses the canonical issuer's output shape and private PTY but
generates a fake random string; no registry is opened. The temporary private
directories are removed on normal completion/failure. A hard kill could leave
a synthetic-only directory in /tmp; remove only the identified test directory.
The remote synthetic path rejects a second issuance against the same receipt.
The test does not authorize or perform real issuance.

## Protocol and durable receipts

1. Verify the user/hostname, trusted ancestor directories, owner-only final
   directories and existing remote receipt status. Never overwrite a
   credential or a prior issuance receipt.
2. Generate ephemeral RSA-2048 keys in memory; send only the public key
   over existing strict pinned SSH. The remote wrapper runs under the existing
   operator sudo identity, never adds a login/key/grant. Its private PTY calls
   the canonical local Watchtower CLI at /usr/local/bin/gway-remote with
   exactly bearer issue --scope gway:read --days 1. The CLI drops to its
   existing fixed auth identity. The outer sudo/SSH stream carries only
   public input and ciphertext plus nonsecret metadata, not PTY plaintext.
3. Both hosts persist a create-only, fsynced attempt receipt before starting
   any possible issuance (local before SSH, remote before invoking CLI).
   A nonblocking exclusive lock and the permanent receipt prevent another
   issuance even under a different attempt ID. The remote wrapper validates
   RSA encryption before issuing; bounded issuer PTY deadline, strict
   output format, fixed commands, no shell interpolation of secrets.
4. Once the canonical issuer returns a valid bearer, persist only its
   public key ID, scope, lifetime, attempt, start/observation timestamps and
   conservative safe_until (start + 86400 s) before encryption. This is a
   conservative usable-until estimate from the Watchtower clock, not a
   queried registry expiry. Keep both hosts time-synchronized.
5. Encrypt with RSA-OAEP SHA-256/MGF1 SHA-256, decrypt in memory on the authorized local host,
   validate the bearer format and key ID, store using existing atomic
   credential_store.store. Verify regular owner-only 0600 file. Persist
   local stored receipt after file fsync. Remote issued means issuance
   succeeded, not necessarily delivery. No plaintext in shell arguments,
   environment, transcripts, returned diagnostics, logs, source or
   temporary disk files except the approved final credential file. Key
   bytes use anonymous memory FDs for OpenSSL; core dumps disabled.
   This is not protection against a privileged host-memory inspector,
   swap, compromised host, or an operator choosing to trace private
   subprocesses. Never treat ordinary sudo I/O audit as proof of host
   confidentiality.

## Local authorization policy

Real status and issuance fail closed unless the administrator has separately
provisioned /etc/intercaller/p4d-policy.json with exactly the approved uid
(positive integer), absolute home and hostname. The file and ancestors must
be root-owned and not writable by group or others; symlinks, duplicate keys,
unknown fields and identity mismatches are rejected. No CLI/environment
override is provided. The receipt directory remains fixed relative to the
approved home. The policy is not installed by this repository or its tests.
Pinned SSH, remote issuer, scope, lifetime and receipt checks remain fixed.

## Real issuance gate — not authorized by this implementation

Only after synthetic tests, review/green CI, explicit operator confirmation
that no previous dedicated P4d bearer is outstanding (or previous issuance
is reconciled and revoked), and separate authorization for one 24h gway:read
bearer, run the following on the authorized local host as the approved account from the reviewed checkout:

    /usr/bin/python3 -B watchtower_bearer_transfer.py --status

Require both receipts absent, credential absent, and reconciliation
not_attempted. A missing receipt does not establish that no earlier manual
issuance occurred. Check operator records independently. If the previous
issuance status is ambiguous, stop without running the next command.

    /usr/bin/python3 -B watchtower_bearer_transfer.py --issue-real P4D-ONE-24H-READ-NO-PRIOR-BEARER

This exact flag is a local explicit operator interlock, not a new server
authorization boundary. Do not execute in CI or during synthetic validation.
This creates only the owner-private destination and receipt directories as
needed. Fixed destination: /home/example/.config/intercaller/private/watchtower-read.bearer.
Local receipt: same directory, p4d-issuance.json. Watchtower receipt:
root-owned /var/lib/intercaller-p4d/p4d-issuance.json. Receipts contain no
credential; preserve them through failures and cleanup. Do not delete them
to retry. The wrapper does not issue or acquire OAuth refresh tokens, deploy
services, change enrollment, access unrelated credentials, or call MCP tools.

## Failure reconciliation

Run --status only (metadata and public receipt fields; no token read).
- not_attempted: neither receipt nor credential exists; still independently
  confirm no prior issuance and obtain separate authorization.
- stored_metadata_confirmed: matching attempt, key ID and timestamps, local
  stored and remote issued, private regular file present. This is storage
  evidence only, not live authentication, exact registry scope/expiry or
  proof against replacement by the same user. Proceed only with the
  separately reviewed P4d native read-only acceptance.
- issued_not_confirmed_stored_revoke_or_reconcile: remote has public ID
  but local storage/receipt missing or mismatched. Stop. Operator checks
  canonical receipt, explicitly revokes that exact dedicated ID on
  Watchtower using sudo gway-remote bearer revoke KEY_ID; do not blindly
  retry, overwrite or remove a possibly installed file.
- uncertain_stop_no_retry: no trustworthy issued receipt. A process may
  have died after registry commit but before the public ID receipt. The
  wrapper deliberately cannot reconstruct a secret or identify a unique
  issued ID in that gap. Operator must reconcile nonsecret registry
  issuance metadata and time window under the existing authorized admin
  procedure. If identification is ambiguous, keep blocked until verified
  revocation or expiry; never delete receipts or issue again automatically.

Once acceptance is complete or abandoned, revoke the dedicated key via the
canonical operator mechanism and separately authorize deletion of exactly
the dedicated local file. Keep sanitized receipts as evidence. This wrapper
has no reset/revoke/retry or automatic rotation operation.
