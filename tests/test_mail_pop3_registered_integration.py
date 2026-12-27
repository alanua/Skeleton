"""Hermetic private-credential registration tests, no network/real secrets."""
from __future__ import annotations

import json
from pathlib import Path
import pytest

from integrations.mail_pop3_registered import (
    Pop3RegistrationBlocked,
    build_registered_pop3_provider,
)


def env_with_credentials(tmp_path: Path, *, approved=True):
    path = tmp_path / "credentials"
    path.mkdir()
    (path / "mail-pop3-read-approval").write_text(
        "acct:pop3-iua-primary:mail.pop3.readonly" if approved else "acct:wrong",
        encoding="utf-8",
    )
    (path / "mail-pop3-namespace-key").write_text("a" * 64, encoding="ascii")
    (path / "skeleton-secret-reference-index").write_text(json.dumps({
        "schema": "skeleton.secret_reference_index.v1",
        "registrations": [
            {"service_id": "mail-pop3-iua", "alias": key,
             "provider": "bitwarden", "reference_id": f"testref:{key}"}
            for key in ("login", "password")
        ],
    }), encoding="utf-8")
    (path / "bitwarden-access-token").write_text("synthetic-token", encoding="ascii")
    return {"CREDENTIALS_DIRECTORY": str(path), "HOME": str(tmp_path),
            "PATH": "/usr/bin:/bin"}


def test_missing_authority_denies_before_any_secret_request():
    with pytest.raises(Pop3RegistrationBlocked, match="TRUSTED_SYSTEMD"):
        build_registered_pop3_provider(
            account_ref="acct:pop3-iua-primary", authority_environment={}
        )


def test_wrong_account_denied_before_approval_lookup(tmp_path):
    with pytest.raises(Pop3RegistrationBlocked, match="ACCOUNT_NOT_REGISTERED"):
        build_registered_pop3_provider(
            account_ref="acct:another", authority_environment={}
        )


def test_wrong_action_grant_denied_before_broker(tmp_path):
    with pytest.raises(Pop3RegistrationBlocked, match="READ_APPROVAL_DENIED"):
        build_registered_pop3_provider(
            account_ref="acct:pop3-iua-primary",
            authority_environment=env_with_credentials(tmp_path, approved=False),
        )


def test_missing_reference_registration_denied(tmp_path):
    env = env_with_credentials(tmp_path)
    (Path(env["CREDENTIALS_DIRECTORY"]) / "skeleton-secret-reference-index").write_text(
        '{"schema":"skeleton.secret_reference_index.v1","registrations":[]}',
        encoding="utf-8",
    )
    with pytest.raises(Pop3RegistrationBlocked, match="REFERENCE_REGISTRATION_MISSING"):
        build_registered_pop3_provider(
            account_ref="acct:pop3-iua-primary", authority_environment=env
        )


def test_explicit_credential_registration_uses_existing_canonical_broker(tmp_path, monkeypatch):
    env = env_with_credentials(tmp_path)
    from integrations import mail_pop3_registered as reg
    from core.credential_broker import CredentialBroker

    class FakeBwsStore:
        provider = "bitwarden"

        @classmethod
        def from_systemd_credentials(cls, authority_environment, *, server_url=None):
            assert authority_environment is env
            assert server_url == "https://vault.bitwarden.eu"
            return cls()

        def resolve(self, reference, context):
            from core.secret_store import ResolvedSecret
            return ResolvedSecret(
                {"testref:login": "synthetic@example.test",
                 "testref:password": "synthetic-password"}[reference.reference_id]
            )

    class FakePop3Transport:
        def __init__(self):
            self.calls = []

        def user(self, username):
            assert username == "synthetic@example.test"
            self.calls.append("USER")

        def pass_(self, password):
            assert password == "synthetic-password"
            self.calls.append("PASS")

        def uidl(self):
            self.calls.append("UIDL")
            return b"+OK", [b"1 synthetic"], 1

        def top(self, number, lines):
            self.calls.append("TOP0")
            return b"+OK", [b"Subject: Test", b"From: fake@example.test"], 12

        def quit(self):
            self.calls.append("QUIT")

        def close(self):
            self.calls.append("CLOSE")

    fake = FakePop3Transport()
    monkeypatch.setattr(reg, "BwsCliSecretsManagerStore", FakeBwsStore)
    monkeypatch.setattr(reg, "CredentialBroker", CredentialBroker)
    monkeypatch.setattr(reg.RegisteredPop3SessionFactory, "_connector", lambda *a: None, raising=False)

    # Factory connector is code-owned in production; tests can override socket
    # only at the module's POP3_SSL boundary (never a live network call).
    import adapters.pop3_broker_session as broker_session
    monkeypatch.setattr(broker_session.poplib, "POP3_SSL", lambda *a, **k: fake)
    # The factory default connector is bound at definition time; instrument via
    # a factory subclass that installs the fake transport for this test.
    real_factory = reg.RegisteredPop3SessionFactory
    class TestFactory(real_factory):
        def __init__(self, endpoint, *, read_authorization):
            super().__init__(endpoint, connector=lambda *a, **k: fake,
                             read_authorization=read_authorization)
    monkeypatch.setattr(reg, "RegisteredPop3SessionFactory", TestFactory)
    provider = build_registered_pop3_provider(
        account_ref="acct:pop3-iua-primary", authority_environment=env
    )
    from core.mail_provider import MailProviderAccount, MailProviderCursor
    account = MailProviderAccount("acct:pop3-iua-primary", "pop3", 60, 1, "all")
    result = provider.poll(account, MailProviderCursor(account.account_ref), max_messages=1)
    assert len(result.messages) == 1
    assert fake.calls == ["USER", "PASS", "UIDL", "TOP0", "QUIT"]
    assert provider.provider == "pop3"
