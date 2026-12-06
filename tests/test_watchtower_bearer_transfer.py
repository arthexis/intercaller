import json
from pathlib import Path
import secrets
import tempfile
import unittest
from unittest.mock import Mock, patch

import watchtower_bearer_transfer as t


class ProtectedTransferTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.local = Path(self.root.name)/"local"
        self.remote = Path(self.root.name)/"remote"
        self.local.mkdir(mode=0o700)
        self.remote.mkdir(mode=0o700)
        self.attempt = secrets.token_hex(16)
        self.issuer = Mock(side_effect=lambda argv: t.issue_pty(argv))

    def exchange(self, operation, attempt, public):
        self.assertEqual(operation, "synthetic")
        return t.remote_issue(self.remote, attempt, "synthetic", public, issuer=self.issuer)

    def test_local_policy_exact_identity(self):
        p = {"uid": 1234, "home": "/home/example", "hostname": "example-node"}
        home = Path("/home/example")
        self.assertEqual(t.validate_local_policy(p, 1234, home, "example-node"),
                         home / ".config/intercaller/private")
        for bad in ({}, dict(p, uid=True), dict(p, uid=0), dict(p, uid=1235),
                    dict(p, home="/home/other"), dict(p, hostname="other-node"),
                    dict(p, destination="/tmp/other"), dict(p, home="relative")):
            with self.assertRaises(ValueError):
                t.validate_local_policy(bad, 1234, home, "example-node")

    def test_policy_file_fail_closed(self):
        from types import SimpleNamespace
        import io, stat
        meta = SimpleNamespace(st_mode=stat.S_IFREG | 0o644, st_uid=0, st_nlink=1)
        directory = SimpleNamespace(st_mode=stat.S_IFDIR | 0o755, st_uid=0)
        payload = b'{"uid":1234,"home":"/home/example","hostname":"example-node"}'
        def check(data, file_meta=meta, parent_meta=directory):
            with patch.object(Path, "lstat", return_value=parent_meta), \
                 patch.object(t.os, "open", return_value=42), \
                 patch.object(t.os, "fdopen", return_value=io.BytesIO(data)), \
                 patch.object(t.os, "fstat", return_value=file_meta), \
                 patch.object(t.os, "getuid", return_value=1234), \
                 patch.object(Path, "home", return_value=Path("/home/example")), \
                 patch.object(t.socket, "gethostname", return_value="example-node"):
                return t.authorized_local_path()
        self.assertEqual(check(payload), Path("/home/example/.config/intercaller/private"))
        for data in (payload + b" " * 4096, b'{"uid":1234,"uid":1234,"home":"/home/example","hostname":"example-node"}'):
            with self.assertRaises(ValueError):
                check(data)
        for file_meta in (SimpleNamespace(st_mode=stat.S_IFREG | 0o666, st_uid=0, st_nlink=1),
                          SimpleNamespace(st_mode=stat.S_IFREG | 0o644, st_uid=1234, st_nlink=1),
                          SimpleNamespace(st_mode=stat.S_IFREG | 0o644, st_uid=0, st_nlink=2)):
            with self.assertRaises(ValueError):
                check(payload, file_meta)
        with self.assertRaises(ValueError):
            check(payload, parent_meta=SimpleNamespace(st_mode=stat.S_IFDIR | 0o777, st_uid=0))
        with patch.object(Path, "lstat", return_value=directory), patch.object(t.os, "open", side_effect=FileNotFoundError):
            with self.assertRaises(FileNotFoundError):
                t.authorized_local_path()

    def test_success_and_single_attempt(self):
        r = t.receive(self.local, "synthetic", self.attempt, exchange=self.exchange)
        self.assertEqual(r["state"], "stored")
        self.assertEqual(t.destination_state(self.local), "private_regular")
        self.assertEqual(t.reconciliation(t.read_receipt(self.local), t.read_receipt(self.remote),
                                          t.destination_state(self.local)), "stored_metadata_confirmed")
        self.assertFalse("gwr_" in (self.local/t.RECEIPT).read_text())
        self.assertFalse("gwr_" in (self.remote/t.RECEIPT).read_text())
        with self.assertRaises(ValueError):
            t.receive(self.local, "synthetic", self.attempt, exchange=self.exchange)
        self.issuer.assert_called_once()
        private = t.run(["/usr/bin/openssl","genpkey","-algorithm","RSA","-pkeyopt","rsa_keygen_bits:2048"])
        public = t.run(["/usr/bin/openssl","pkey","-pubout"], private)
        with self.assertRaises(FileExistsError):
            self.exchange("synthetic", secrets.token_hex(16), public)
        self.issuer.assert_called_once()

    def test_lost_response_preserves_public_revocation_id_and_blocks_retry(self):
        def lost(op, attempt, public):
            self.exchange(op, attempt, public)
            raise TimeoutError()
        with self.assertRaises(TimeoutError):
            t.receive(self.local, "synthetic", self.attempt, exchange=lost)
        local, remote = t.read_receipt(self.local), t.read_receipt(self.remote)
        self.assertEqual(local["state"], "attempting")
        self.assertEqual(remote["state"], "issued")
        self.assertTrue(t.PUBLIC_ID.fullmatch(remote["key_id"]))
        self.assertEqual(t.reconciliation(local, remote, "absent"),
                         "issued_not_confirmed_stored_revoke_or_reconcile")
        with self.assertRaises(FileExistsError):
            t.receive(self.local, "synthetic", self.attempt, exchange=self.exchange)
        self.issuer.assert_called_once()

    def test_store_failure_preserves_both_receipts(self):
        def failure(*args):
            raise OSError()
        with self.assertRaises(OSError):
            t.receive(self.local, "synthetic", self.attempt, exchange=self.exchange, store=failure)
        local, remote = t.read_receipt(self.local), t.read_receipt(self.remote)
        self.assertEqual(local, remote)
        self.assertEqual(local["state"], "issued")
        self.assertEqual(t.destination_state(self.local), "absent")
        self.issuer.assert_called_once()

    def test_uncertain_issuer_is_not_retried(self):
        self.issuer.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            t.receive(self.local, "synthetic", self.attempt, exchange=self.exchange)
        self.assertEqual(t.read_receipt(self.remote)["state"], "attempting")
        self.assertEqual(t.reconciliation(t.read_receipt(self.local), t.read_receipt(self.remote), "absent"),
                         "uncertain_stop_no_retry")
        self.issuer.assert_called_once()

    def test_invalid_key_preflight_never_issues(self):
        with self.assertRaises(ValueError):
            self.exchange("synthetic", self.attempt, b"not a key")
        self.issuer.assert_not_called()
        self.assertIsNone(t.read_receipt(self.remote))

    def test_pty_deadline_and_malformed_output(self):
        with self.assertRaises(TimeoutError):
            t.issue_pty(["/usr/bin/python3","-c","import time; time.sleep(10)"], seconds=0.1)
        with self.assertRaises(ValueError):
            t.issue_pty(["/usr/bin/python3","-c","print('malformed')"])

    def test_symlink_destination_denied_before_transfer(self):
        (self.local/t.DEST).symlink_to(self.root.name+"/absent")
        with self.assertRaises(ValueError):
            t.receive(self.local, "synthetic", self.attempt, exchange=self.exchange)
        self.issuer.assert_not_called()

    def test_receipt_rejects_unknown_fields(self):
        r=t.begin(self.local,self.attempt,"synthetic")
        with self.assertRaises(ValueError):
            t.validate_receipt(dict(r,unknown="synthetic"))
        self.assertEqual(t.reconciliation(r,None,"absent"),"uncertain_stop_no_retry")
