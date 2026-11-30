from __future__ import annotations

import hashlib
from pathlib import Path
import tempfile
import unittest

from integrations.mail_pop3_index import MailIndexError, MailUidlIndex, InventoryReceipt


class FakeSession:
    def __init__(self, lines=None, *, status=b"+OK 2 messages", fail=False):
        self.lines = lines if lines is not None else [b"1 synthetic-uid-A", b"2 synthetic-uid-B"]
        self.status = status
        self.fail = fail
        self.calls = []

    def uidl(self):
        self.calls.append("UIDL")
        if self.fail:
            raise OSError("private connection failed")
        return (self.status, self.lines, 27)

    def dele(self, *_):
        raise AssertionError("MUST NEVER DELETE")


class MailUidlIndexTests(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.path = Path(self.t.name) / "mail-private" / "uidl.sqlite"
        self.salt = b"synthetic-test-salt-not-for-production-00001"
        self.db = MailUidlIndex(self.path, salt=self.salt)
        self.session = FakeSession()
        self.allowed = lambda account: account == "account-a"

    def run_sync(self, account="account-a", session=None, authorized=None):
        return self.db.sync_inventory(
            account_id=account,
            session=self.session if session is None else session,
            authorized=self.allowed if authorized is None else authorized,
        )

    def test_initial_inventory(self):
        receipt=self.run_sync()
        self.assertEqual(receipt, InventoryReceipt("OK","NONE","account-a",2,0))
        self.assertEqual(self.session.calls, ["UIDL"])

    def test_idempotent(self):
        self.run_sync()
        self.assertEqual(self.run_sync().new_count,0)

    def test_known_count(self):
        self.run_sync()
        receipt=self.run_sync()
        self.assertEqual(receipt.known_count,2)

    def test_partial_new(self):
        self.run_sync()
        r=self.run_sync(session=FakeSession([b"1 synthetic-uid-A",b"2 synthetic-uid-C"]))
        self.assertEqual((r.new_count,r.known_count),(1,1))

    def test_cross_account_denied(self):
        r=self.run_sync("account-b")
        self.assertEqual(r.reason,"READ_AUTHORIZATION_REQUIRED")
        self.assertEqual(self.session.calls,[])

    def test_separate_account_index(self):
        s=FakeSession()
        self.db.sync_inventory(account_id="account-a",session=s,authorized=lambda _:True)
        r=self.db.sync_inventory(account_id="account-b",session=s,authorized=lambda _:True)
        self.assertEqual(r.new_count,2)

    def test_no_permission(self):
        r=self.run_sync(authorized=lambda _a:False)
        self.assertEqual(r.status,"BLOCKED")
        self.assertEqual(self.session.calls,[])

    def test_verifier_error(self):
        def error(_): raise RuntimeError("private")
        r=self.run_sync(authorized=error)
        self.assertEqual(r.reason,"READ_AUTHORIZATION_REQUIRED")
        self.assertEqual(self.session.calls,[])

    def test_invalid_account(self):
        self.assertEqual(self.run_sync(account="BAD@ADDRESS").reason,"INVALID_ACCOUNT")

    def test_missing_uidl(self):
        self.assertEqual(self.run_sync(session=object()).reason,"READ_ONLY_SESSION_REQUIRED")

    def test_connection_error(self):
        s=FakeSession(fail=True)
        self.assertEqual(self.run_sync(session=s).reason,"UIDL_UNAVAILABLE_OR_INVALID")

    def test_no_raw_uidl_persisted(self):
        self.run_sync()
        db_bytes=self.path.read_bytes()
        self.assertNotIn(b"synthetic-uid-A",db_bytes)
        self.assertNotIn(b"synthetic-uid-B",db_bytes)

    def test_uidl_duplicate_rejected(self):
        s=FakeSession([b"1 duplicate",b"2 duplicate"])
        self.assertEqual(self.run_sync(session=s).status,"INDETERMINATE")

    def test_message_index_duplicate_rejected(self):
        s=FakeSession([b"1 distinct",b"1 other"])
        self.assertEqual(self.run_sync(session=s).status,"INDETERMINATE")

    def test_bad_line(self):
        s=FakeSession([b"1 only",b"not-uidl"])
        self.assertEqual(self.run_sync(session=s).status,"INDETERMINATE")

    def test_control_character_uidl(self):
        s=FakeSession([b"1 malicious\x00value"])
        self.assertEqual(self.run_sync(session=s).status,"INDETERMINATE")

    def test_negative_or_zero_index(self):
        s=FakeSession([b"0 someuid"])
        self.assertEqual(self.run_sync(session=s).status,"INDETERMINATE")

    def test_leading_zero_index(self):
        s=FakeSession([b"01 someuid"])
        self.assertEqual(self.run_sync(session=s).status,"INDETERMINATE")

    def test_bad_success_status(self):
        s=FakeSession(status=b"-ERR failure")
        self.assertEqual(self.run_sync(session=s).status,"INDETERMINATE")

    def test_empty_inventory(self):
        r=self.run_sync(session=FakeSession([]))
        self.assertEqual((r.status,r.new_count,r.known_count),("OK",0,0))

    def test_reopen_persists(self):
        self.run_sync()
        newer=MailUidlIndex(self.path,salt=self.salt)
        r=newer.sync_inventory(account_id="account-a",session=FakeSession(),authorized=lambda _: True)
        self.assertEqual(r.new_count,0)

    def test_missing_salt_rejected(self):
        with self.assertRaises(MailIndexError):
            MailUidlIndex(self.path,salt=b"small")

    def test_read_only_no_mutation_methods(self):
        self.run_sync()
        self.assertEqual(self.session.calls,["UIDL"])

    def test_malformed_response(self):
        class Broken:
            def uidl(self): return ("bad", "bad")
        self.assertEqual(self.run_sync(session=Broken()).status,"INDETERMINATE")


if __name__=="__main__":
    unittest.main()
