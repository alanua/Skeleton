from __future__ import annotations

import pytest

from adapters.pop3_mail_provider import Pop3MailProvider
from core.mail_operations import MailOperationError
from core.mail_provider import MailProviderBatch, MailProviderAccount, MailProviderCursor
from core.mail_pop3_readonly_canary import (
    Pop3ReadonlyCanaryError, run_pop3_readonly_canary,
    blocked_pop3_readonly_receipt, allowed_pop3_canary_accounts,
)


class SyntheticPop:
    def __init__(self, uidls=None):
        self.uidls = [b"1 synthetic-uid"] if uidls is None else uidls
        self.calls = []

    def uidl(self):
        self.calls.append("UIDL")
        return b"+OK", self.uidls, 32

    def top(self, num, lines):
        self.calls.append("TOP0")
        assert lines == 0
        return b"+OK", [b"Subject: Synthetic canary", b"From: nobody@example.invalid"], 65

    def dele(self, *_):
        raise AssertionError("MUST NEVER DELETE")

    def retr(self, *_):
        raise AssertionError("MUST NEVER RETRIEVE BODY")


def factory(s=None):
    s = s or SyntheticPop()
    def build(account_alias):
        assert account_alias == "acct:pop3-iua-primary"
        return Pop3MailProvider(
            session_factory=lambda _account: s,
            allowed_account_refs=frozenset({"acct:pop3-iua-primary"}),
            namespace_key=b"synthetic-dedicated-private-key-for-tests-12345",
        )
    return build, s


def test_registered_account_success_and_content_not_exposed():
    build, session = factory()
    r=run_pop3_readonly_canary(account_alias="acct:pop3-iua-primary", provider_factory=build)
    assert r["success_criteria"] == "met"
    assert r["probed_message_count"] == 1
    assert r["content_exposed"] is False
    assert "Synthetic canary" not in repr(r)
    assert session.calls == ["UIDL", "TOP0"]


def test_empty_mailbox_passes():
    build, s=factory(SyntheticPop([]))
    assert run_pop3_readonly_canary(
        account_alias="acct:pop3-iua-primary", provider_factory=build
    )["probed_message_count"] == 0
    assert s.calls == ["UIDL"]


def test_unregistered_account_no_provider_factory_invocation():
    called = []
    with pytest.raises(Pop3ReadonlyCanaryError, match="POP3_ACCOUNT_ALIAS_NOT_ALLOWED"):
        run_pop3_readonly_canary(
            account_alias="acct:unknown", provider_factory=lambda x: called.append(x)
        )
    assert called == []


def test_missing_provider_factory():
    with pytest.raises(Pop3ReadonlyCanaryError, match="POP3_REGISTERED_PROVIDER_REQUIRED"):
        run_pop3_readonly_canary(account_alias="acct:pop3-iua-primary", provider_factory=None)


def test_wrong_provider_type():
    with pytest.raises(Pop3ReadonlyCanaryError, match="POP3_PROVIDER_MISMATCH"):
        run_pop3_readonly_canary(
            account_alias="acct:pop3-iua-primary",
            provider_factory=lambda x: type("Wrong", (), {"provider": "gmail"})(),
        )


def test_response_overlimit():
    class Fake:
        provider="pop3"
        def poll(self, account, cursor, *, max_messages):
            return MailProviderBatch(account.account_ref, "pop3", (object(),object()), None)
    with pytest.raises(Pop3ReadonlyCanaryError, match="POP3_READONLY_BOUNDS_VIOLATION"):
        run_pop3_readonly_canary(account_alias="acct:pop3-iua-primary",provider_factory=lambda _:Fake())


def test_error_message_redacted():
    class Fake:
        provider="pop3"
        def poll(self, *args, **kwargs):
            raise RuntimeError("PRIVATE_PASSWORD_SHOULD_NOT_APPEAR")
    with pytest.raises(Pop3ReadonlyCanaryError) as exc:
        run_pop3_readonly_canary(account_alias="acct:pop3-iua-primary",provider_factory=lambda _:Fake())
    assert "PRIVATE_PASSWORD_SHOULD_NOT_APPEAR" not in str(exc.value)


def test_mail_operation_error_redacted():
    class Fake:
        provider="pop3"
        def poll(self, *args, **kwargs):
            raise MailOperationError("UNTRUSTED_PAYLOAD", "PRIVATE_DATA")
    with pytest.raises(Pop3ReadonlyCanaryError) as exc:
        run_pop3_readonly_canary(account_alias="acct:pop3-iua-primary",provider_factory=lambda _:Fake())
    assert exc.value.reason_code == "POP3_READONLY_BLOCKED"


def test_public_blocked_receipt_unknown_account_redacted():
    result=blocked_pop3_readonly_receipt(account_alias="private@mail.example",reason_code="SECRET_VALUE")
    assert result["account_alias"]=="UNREGISTERED"
    assert result["stable_reason"]=="POP3_READONLY_BLOCKED"
    assert "private@mail.example" not in str(result)


def test_public_blocked_receipt_registered_account():
    result=blocked_pop3_readonly_receipt(account_alias="acct:pop3-iua-primary",reason_code="POP3_UIDL_UNAVAILABLE")
    assert result["account_alias"]=="acct:pop3-iua-primary"
    assert result["stable_reason"]=="POP3_UIDL_UNAVAILABLE"
    assert result["content_exposed"] is False


def test_allowed_aliases_are_code_owned():
    assert allowed_pop3_canary_accounts()==("acct:pop3-iua-primary",)
