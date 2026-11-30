from __future__ import annotations

import hashlib
from pathlib import Path
import tempfile
import unittest

from integrations.mail_operator_grants import MailGrantError, MailGrantStore, MailOperationGrant


AUTH = hashlib.sha256(b"mail.auth.v1").hexdigest()
SEND_A = hashlib.sha256(b"account-a|send|draft-1").hexdigest()
SEND_B = hashlib.sha256(b"account-a|send|draft-2").hexdigest()


class MailOperatorGrantTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.now = [1000]
        self.path = Path(self.temp.name) / "grants.sqlite"
        self.proof = object()
        self.verifier = lambda proof, account, action, resource: proof is self.proof
        self.store = MailGrantStore(self.path, issuer_verifier=self.verifier,
                                    clock=lambda: self.now[0])

    def issue(self, *, account="account-a", action="mail.auth", resource=AUTH, ttl=120):
        return self.store.issue(account_id=account, action=action,
                                resource_digest=resource, operator_proof=self.proof,
                                ttl_seconds=ttl)

    def test_issue_then_consume_auth(self):
        g = self.issue()
        self.assertTrue(self.store.verify_pop3_auth(g, "account-a", "mail.auth"))

    def test_auth_replay_is_rejected(self):
        g = self.issue()
        self.assertTrue(self.store.verify_pop3_auth(g, "account-a", "mail.auth"))
        self.assertFalse(self.store.verify_pop3_auth(g, "account-a", "mail.auth"))

    def test_replay_rejected_after_reopen(self):
        g = self.issue()
        self.assertTrue(self.store.verify_pop3_auth(g, "account-a", "mail.auth"))
        reopened = MailGrantStore(self.path, issuer_verifier=self.verifier,
                                  clock=lambda: self.now[0])
        self.assertFalse(reopened.verify_pop3_auth(g, "account-a", "mail.auth"))

    def test_wrong_account_does_not_consume(self):
        g = self.issue()
        self.assertFalse(self.store.verify_pop3_auth(g, "account-b", "mail.auth"))
        self.assertTrue(self.store.verify_pop3_auth(g, "account-a", "mail.auth"))

    def test_wrong_action_does_not_consume(self):
        g = self.issue()
        self.assertFalse(self.store.verify_pop3_auth(g, "account-a", "mail.send"))
        self.assertTrue(self.store.verify_pop3_auth(g, "account-a", "mail.auth"))

    def test_ttl_expiry(self):
        g = self.issue(ttl=10)
        self.now[0] = 1010
        self.assertFalse(self.store.verify_pop3_auth(g, "account-a", "mail.auth"))

    def test_expired_ticket_stays_denied(self):
        g = self.issue(ttl=10)
        self.now[0] = 1020
        self.assertFalse(self.store.verify_pop3_auth(g, "account-a", "mail.auth"))
        self.now[0] = 1001
        self.assertFalse(self.store.verify_pop3_auth(g, "account-a", "mail.auth"))

    def test_missing_operator_verification(self):
        with self.assertRaises(MailGrantError):
            self.store.issue(account_id="account-a", action="mail.auth",
                             resource_digest=AUTH, operator_proof=object())

    def test_no_operator_verifier(self):
        with self.assertRaises(TypeError):
            MailGrantStore(self.path)
        with self.assertRaises(MailGrantError):
            MailGrantStore(self.path, issuer_verifier=None)

    def test_issue_does_not_accept_caller_chosen_verifier(self):
        with self.assertRaises(TypeError):
            self.store.issue(account_id="account-a", action="mail.auth",
                             resource_digest=AUTH, operator_proof=object(),
                             operator_verified=lambda *_: True)

    def test_bad_account_rejected(self):
        with self.assertRaises(MailGrantError):
            self.issue(account="Bad Address!")

    def test_invalid_operation(self):
        with self.assertRaises(MailGrantError):
            self.issue(action="system.execute")

    def test_bad_resource_digest(self):
        with self.assertRaises(MailGrantError):
            self.issue(resource="not-a-digest")

    def test_short_ttl(self):
        with self.assertRaises(MailGrantError):
            self.issue(ttl=0)

    def test_large_ttl(self):
        with self.assertRaises(MailGrantError):
            self.issue(ttl=601)

    def test_not_integer_ttl(self):
        with self.assertRaises(MailGrantError):
            self.issue(ttl=True)

    def test_mutation_scoped_to_exact_draft(self):
        g = self.issue(action="mail.send", resource=SEND_A)
        self.assertFalse(self.store.consume(g, "account-a", "mail.send", SEND_B))
        self.assertTrue(self.store.consume(g, "account-a", "mail.send", SEND_A))

    def test_delete_not_allowed_by_send(self):
        g = self.issue(action="mail.send", resource=SEND_A)
        self.assertFalse(self.store.consume(g, "account-a", "mail.delete", SEND_A))
        self.assertTrue(self.store.consume(g, "account-a", "mail.send", SEND_A))

    def test_invalid_token_type(self):
        self.assertFalse(self.store.verify_pop3_auth("plaintext-token", "account-a", "mail.auth"))

    def test_unissued_ticket(self):
        self.assertFalse(self.store.verify_pop3_auth(MailOperationGrant("x"*48), "account-a", "mail.auth"))

    def test_token_not_stored_raw(self):
        grant = self.issue()
        self.assertNotIn(grant.token.encode("ascii"), self.path.read_bytes())
        self.assertNotIn(grant.token, repr(grant))

    def test_independent_grants(self):
        g1 = self.issue()
        g2 = self.issue()
        self.assertTrue(self.store.verify_pop3_auth(g1, "account-a", "mail.auth"))
        self.assertTrue(self.store.verify_pop3_auth(g2, "account-a", "mail.auth"))

    def test_account_specific_action_only(self):
        g = self.issue(account="account-b")
        self.assertFalse(self.store.verify_pop3_auth(g, "account-a", "mail.auth"))
        self.assertTrue(self.store.verify_pop3_auth(g, "account-b", "mail.auth"))

    def test_grant_can_bridge_to_pop3_callback(self):
        # This is a local-only compatibility check, not a live operator proof.
        g = self.issue()
        self.assertTrue(self.store.verify_pop3_auth(g, "account-a", "mail.auth"))
        self.assertFalse(self.store.verify_pop3_auth(g, "account-a", "mail.auth"))


if __name__ == "__main__":
    unittest.main()
