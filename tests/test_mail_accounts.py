from __future__ import annotations

import unittest

from integrations.mail_accounts import (
    MailAccount, MailAction, MailContractError, MailProtocol,
    MailProvider, MailRegistry, Scope,
)


def registry(protocol=MailProtocol.POP3, *, outgoing=True, verified=True,
             bound=True, enabled=True, tls=True):
    return MailRegistry(
        {"provider": MailProvider("provider", protocol, outgoing, tls)},
        {"account-a": MailAccount("account-a", "provider", enabled, bound, verified),
         "account-b": MailAccount("account-b", "provider", True, True, True)},
    )


class MailAccountContractTests(unittest.TestCase):
    def test_multi_account(self):
        r = registry()
        self.assertTrue(r.decide(account_id="account-a", action=MailAction.READ).allowed)
        self.assertTrue(r.decide(account_id="account-b", action=MailAction.READ).allowed)

    def test_unknown_account(self):
        self.assertEqual(registry().decide(account_id="missing", action=MailAction.READ).reason, "UNKNOWN_ACCOUNT")

    def test_unknown_action(self):
        self.assertEqual(registry().decide(account_id="account-a", action="send").reason, "UNKNOWN_ACTION")

    def test_disabled(self):
        self.assertEqual(registry(enabled=False).decide(account_id="account-a", action=MailAction.AUTH).reason, "ACCOUNT_DISABLED")

    def test_cross_account(self):
        self.assertEqual(registry().decide(account_id="account-a", target_account_id="account-b", action=MailAction.READ).reason, "CROSS_ACCOUNT_DENIED")

    def test_missing_binding(self):
        self.assertEqual(registry(bound=False).decide(account_id="account-a", action=MailAction.AUTH).reason, "CREDENTIAL_NOT_BOUND")

    def test_auth_allowed_before_verification(self):
        self.assertTrue(registry(verified=False).decide(account_id="account-a", action=MailAction.AUTH).allowed)

    def test_read_requires_auth(self):
        self.assertEqual(registry(verified=False).decide(account_id="account-a", action=MailAction.READ).reason, "AUTH_NOT_VERIFIED")

    def test_pop3_read(self):
        self.assertEqual(registry().decide(account_id="account-a", action=MailAction.READ).scope, Scope.REMOTE)

    def test_pop3_search_local(self):
        self.assertEqual(registry().decide(account_id="account-a", action=MailAction.SEARCH).scope, Scope.LOCAL)

    def test_pop3_draft_local(self):
        self.assertEqual(registry().decide(account_id="account-a", action=MailAction.DRAFT).scope, Scope.LOCAL)

    def test_pop3_move_unsupported(self):
        self.assertEqual(registry().decide(account_id="account-a", action=MailAction.MOVE).reason, "PROVIDER_UNSUPPORTED")

    def test_pop3_delete_unsupported(self):
        self.assertEqual(registry().decide(account_id="account-a", action=MailAction.DELETE).reason, "PROVIDER_UNSUPPORTED")

    def test_imap_move_requires_approval(self):
        self.assertEqual(registry(MailProtocol.IMAP).decide(account_id="account-a", action=MailAction.MOVE).reason, "TRUSTED_ACTION_EXECUTOR_REQUIRED")

    def test_imap_move_cannot_be_authorized_by_query_boolean(self):
        with self.assertRaises(TypeError):
            registry(MailProtocol.IMAP).decide(account_id="account-a", action=MailAction.MOVE, approval_verified=True)

    def test_api_delete_requires_approval(self):
        self.assertEqual(registry(MailProtocol.API).decide(account_id="account-a", action=MailAction.DELETE).reason, "TRUSTED_ACTION_EXECUTOR_REQUIRED")

    def test_api_delete_cannot_be_authorized_by_query_boolean(self):
        with self.assertRaises(TypeError):
            registry(MailProtocol.API).decide(account_id="account-a", action=MailAction.DELETE, approval_verified=True)

    def test_send_requires_approval(self):
        self.assertEqual(registry().decide(account_id="account-a", action=MailAction.SEND).reason, "TRUSTED_ACTION_EXECUTOR_REQUIRED")

    def test_send_cannot_be_authorized_by_query_boolean(self):
        with self.assertRaises(TypeError):
            registry().decide(account_id="account-a", action=MailAction.SEND, approval_verified=True)

    def test_no_outgoing(self):
        self.assertEqual(registry(outgoing=False).decide(account_id="account-a", action=MailAction.SEND).reason, "PROVIDER_UNSUPPORTED")

    def test_insecure_provider(self):
        self.assertEqual(registry(tls=False).decide(account_id="account-a", action=MailAction.AUTH).reason, "PROVIDER_UNSUPPORTED")

    def test_invalid_provider(self):
        with self.assertRaises(MailContractError):
            MailProvider("BAD ID", MailProtocol.POP3, True)

    def test_invalid_account(self):
        with self.assertRaises(MailContractError):
            MailAccount("X!", "provider")

    def test_provider_mismatch(self):
        with self.assertRaises(MailContractError):
            MailRegistry({"wrong": MailProvider("provider", MailProtocol.POP3, True)}, {})

    def test_account_mismatch(self):
        with self.assertRaises(MailContractError):
            MailRegistry({"provider": MailProvider("provider", MailProtocol.POP3, True)},
                         {"wrong": MailAccount("account", "provider")})

    def test_missing_provider(self):
        with self.assertRaises(MailContractError):
            MailRegistry({}, {"account-a": MailAccount("account-a", "provider")})

    def test_account_model_no_secret_fields(self):
        self.assertEqual(set(MailAccount.__dataclass_fields__), {"account_id", "provider_id", "enabled", "credential_bound", "auth_verified"})


if __name__ == "__main__":
    unittest.main()
